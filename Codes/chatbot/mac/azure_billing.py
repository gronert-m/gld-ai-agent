"""Read-only Azure billing snapshots, separate from local token metering."""
from collections import defaultdict
import copy
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import UUID

import httpx

ARM = 'https://management.azure.com'
LINKS = {'azure_portal': 'https://portal.azure.com/#view/Microsoft_Azure_CostManagement/Menu/~/overview',
         'sponsorship': 'https://www.microsoftazuresponsorships.com/balance'}
MAX_BYTES = 2 * 1024 * 1024
MAX_PAGES = 8
COOLDOWN = 60
PROFILE = re.compile(r'/providers/Microsoft\.Billing/billingAccounts/[A-Za-z0-9_.:-]+/billingProfiles/[A-Za-z0-9_.:-]+', re.I)


class BillingError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or now()).isoformat()


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise BillingError('A valid date and time with a timezone is required.') from None


def amount(value):
    try:
        if value is None or isinstance(value, bool):
            raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or abs(result) > Decimal('1e15'):
            raise ValueError()
        return result
    except (InvalidOperation, ValueError):
        raise BillingError('Azure returned an invalid monetary amount. No total was calculated.') from None


def currency(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Z]{3}', value):
        raise BillingError('Azure did not return a valid currency. No total was calculated.')
    return value


def clean_text(value, limit=200):
    return value[:limit] if isinstance(value, str) else ''


def object_data(value):
    if not isinstance(value, dict):
        raise BillingError('Azure returned an invalid billing record. No total was calculated.')
    return value


def money_rows(values, field='amount'):
    return [{'currency': code, field: str(value)} for code, value in sorted(values.items())]


def empty_section(message='Refresh Azure to load billing data.'):
    return {'status': 'not_configured', 'message': message, 'updated_at': None,
            'totals': [], 'services': [], 'daily': [], 'period': {},
            'balances': [], 'lots': [], 'scope_label': '',
            'foundry': {'status': 'not_configured', 'message': message, 'totals': [], 'resource_name': ''}}


def parse_cost(pages, start, end):
    totals, services, daily = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    count = 0
    for page in pages:
        props = object_data(object_data(page).get('properties', {}))
        rows = props.get('rows')
        if not isinstance(rows, list):
            raise BillingError('Azure cost rows were missing. No total was calculated.')
        if not rows:
            continue
        columns = props.get('columns', [])
        if not isinstance(columns, list):
            raise BillingError('Azure cost columns were unexpected. No total was calculated.')
        names = [object_data(column).get('name') for column in columns]
        if not all(isinstance(name, str) for name in names):
            raise BillingError('Azure cost columns were unexpected. No total was calculated.')
        if len(set(names)) != len(names) or not {'Cost', 'Currency', 'UsageDate', 'ServiceName'}.issubset(names):
            raise BillingError('Azure cost columns were unexpected. No total was calculated.')
        for values in rows:
            if not isinstance(values, list) or len(values) != len(names):
                raise BillingError('Azure returned an incomplete cost row. No total was calculated.')
            row = dict(zip(names, values))
            value, code = amount(row['Cost']), currency(row['Currency'])
            try:
                day = datetime.strptime(str(row['UsageDate']), '%Y%m%d').date().isoformat()
            except (ValueError, TypeError):
                raise BillingError('Azure returned an invalid usage date. No total was calculated.') from None
            if not start.date().isoformat() <= day <= end.date().isoformat():
                raise BillingError('Azure returned costs outside the requested period.')
            service = clean_text(row['ServiceName']) or 'Unspecified service'
            totals[code] += value
            services[service, code] += value
            daily[day, code] += value
            count += 1
    return {'status': 'ok' if count else 'unavailable',
            'message': ('Azure-reported month-to-date cost before credits, not a final invoice. Reporting can be delayed.' if count else
                        'Azure returned no cost rows for this period. This is not a verified zero balance.'),
            'updated_at': stamp(), 'period': {'start': stamp(start), 'end': stamp(end)},
            'totals': money_rows(totals),
            'services': [{'service': service, 'currency': code, 'amount': str(value)} for (service, code), value in sorted(services.items())],
            'daily': [{'date': day, 'currency': code, 'amount': str(value)} for (day, code), value in sorted(daily.items())]}


def parse_credits(lots, at=None):
    at = at or now()
    balances, details, seen = defaultdict(Decimal), [], {}
    uncertain = estimated = False
    for lot in lots:
        lot = object_data(lot)
        ident = lot.get('id') or lot.get('name')
        if not isinstance(ident, str) or not ident:
            raise BillingError('Azure returned an unidentified credit lot. No balance was calculated.')
        if ident in seen:
            if seen[ident] != lot:
                raise BillingError('Azure returned conflicting credit lots. No balance was calculated.')
            continue
        seen[ident] = lot
        props = object_data(lot.get('properties', {}))
        source = props.get('source')
        # A consumption commitment is not a promotional credit balance.
        if source == 'ConsumptionCommitment':
            continue
        if source not in {'PurchasedCredit', 'PromotionalCredit'}:
            uncertain = True
            continue
        closed = object_data(props.get('closedBalance', {}))
        value, code = amount(closed.get('value')), currency(closed.get('currency'))
        original = object_data(props.get('originalAmount') or {})
        original_value = (str(amount(original['value'])) if 'value' in original and original.get('currency') == code else None)
        begin = timestamp(props['startDate']) if props.get('startDate') else None
        end = timestamp(props['expirationDate']) if props.get('expirationDate') else None
        status = props.get('status')
        if status not in {'Active', 'Expiring', 'Inactive', 'Expired', 'Complete', 'Canceled'}:
            uncertain = True
        active = status in {'Active', 'Expiring'} and (begin is None or begin <= at) and (end is None or at < end)
        balances[code] += value if active else Decimal(0)
        estimated = estimated or bool(props.get('isEstimatedBalance'))
        details.append({'name': clean_text(lot.get('name')), 'currency': code, 'remaining': str(value),
                        'original': original_value, 'status': clean_text(status) or 'Unknown',
                        'expires_at': stamp(end) if end else None, 'source': source})
    if uncertain:
        raise BillingError('Azure returned credit lots with an unknown type or status. Check the portal; no combined balance was calculated.')
    return {'status': 'ok' if details else 'unavailable', 'updated_at': stamp(),
            'message': ('Credit balance after the latest invoice, across this billing profile; not a live Foundry-only balance.'
                        + (' Azure marks some balances as estimated.' if estimated else '') if details else
                        'No credit lots were returned. This does not confirm that your account has no credits.'),
            'balances': money_rows(balances, 'remaining'), 'lots': details, 'scope_label': ''}


class AzureBilling:
    def __init__(self, path, credential, endpoint, *, http_factory=None):
        self.path = Path(path)
        self.credential = credential
        self.endpoint = endpoint
        self.http_factory = http_factory or (lambda: httpx.Client(timeout=httpx.Timeout(20, connect=10), follow_redirects=False, trust_env=False))
        self.lock = threading.RLock()
        self.thread = None
        self.refreshing = False
        self.error = None
        self.last_attempt = None
        self.next_refresh = 0
        self.deadline = None
        self.data = {'subscription_id': '', 'subscriptions': [], 'snapshots': {}, 'manual': []}
        if self.path.exists() or self.path.is_symlink():
            try:
                if self.path.is_symlink():
                    raise ValueError()
                value = json.loads(self.path.read_text(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                if (not isinstance(value, dict) or not all(key in value for key in self.data)
                        or not isinstance(value['subscription_id'], str)
                        or not isinstance(value['subscriptions'], list)
                        or not all(isinstance(row, dict) and all(isinstance(row.get(key), str) for key in ('id', 'name', 'offer')) for row in value['subscriptions'])
                        or not isinstance(value['snapshots'], dict)
                        or not all(isinstance(row, dict) and all(isinstance(section, dict) for section in row.values())
                                   for row in value['snapshots'].values())
                        or not isinstance(value['manual'], list)
                        or not all(isinstance(row, dict) and 'used' in row
                                   and all(isinstance(row.get(key), str) for key in ('subscription_id', 'as_of', 'recorded_at', 'remaining', 'currency', 'source'))
                                   for row in value['manual'])):
                    raise ValueError()
                for row in value['manual']:
                    timestamp(row['as_of'])
                    timestamp(row['recorded_at'])
                    currency(row['currency'])
                    if (amount(row['remaining']) < 0 or (row['used'] is not None and amount(row['used']) < 0)
                            or row['source'] not in LINKS):
                        raise ValueError()
                self.data = value
            except (OSError, ValueError):
                self.error = 'Saved billing records could not be read. The existing file has not been replaced.'
                self.read_error = True

    def _save(self):
        if getattr(self, 'read_error', False):
            raise BillingError('Saved billing records are unreadable. Restore the local billing file before saving new records.')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(prefix='billing-', dir=self.path.parent)
        try:
            with os.fdopen(descriptor, 'w') as stream:
                json.dump(self.data, stream, allow_nan=False)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def status(self):
        with self.lock:
            sub = self.data['subscription_id']
            saved = self.data['snapshots'].get(sub, {})
            manual = [row for row in self.data['manual'] if row['subscription_id'] == sub]
            return copy.deepcopy({'settings': {'subscription_id': sub}, 'subscriptions': self.data['subscriptions'],
                'refreshing': self.refreshing, 'last_attempt': self.last_attempt, 'error': self.error,
                'cost': saved.get('cost', empty_section()), 'credits': saved.get('credits', empty_section()),
                'manual': sorted(manual, key=lambda row: (timestamp(row['as_of']), timestamp(row['recorded_at'])), reverse=True)[:20], 'links': LINKS})

    def configure(self, subscription_id):
        with self.lock:
            if self.refreshing:
                raise BillingError('Wait for the billing refresh to finish before switching subscriptions.')
            if subscription_id and subscription_id not in {row['id'] for row in self.data['subscriptions']}:
                raise BillingError('Choose a subscription returned by Refresh Azure.')
            previous = self.data['subscription_id']
            self.data['subscription_id'] = subscription_id
            try:
                self._save()
            except (OSError, BillingError):
                self.data['subscription_id'] = previous
                raise
            self.error = None
            self.next_refresh = 0
            return self.status()

    def record_manual(self, remaining, used, code, as_of, source):
        value = amount(remaining)
        consumed = amount(used) if used is not None else None
        if value < 0 or (consumed is not None and consumed < 0):
            raise BillingError('Enter nonnegative amounts from the portal.')
        code = currency(code)
        at = timestamp(as_of)
        if at > now() + timedelta(minutes=5):
            raise BillingError('The balance observation cannot be in the future.')
        if source not in {'azure_portal', 'sponsorship'}:
            raise BillingError('Choose the Azure or Sponsorship portal as the source.')
        with self.lock:
            if self.refreshing:
                raise BillingError('Wait for the billing refresh to finish before recording a balance.')
            record = {'id': secrets.token_hex(8), 'subscription_id': self.data['subscription_id'],
                      'remaining': str(value), 'used': str(consumed) if consumed is not None else None,
                      'currency': code, 'as_of': stamp(at), 'recorded_at': stamp(), 'source': source}
            self.data['manual'].append(record)
            try:
                self._save()
            except (OSError, BillingError):
                self.data['manual'].pop()
                raise
            return self.status()

    def refresh(self):
        with self.lock:
            if self.refreshing:
                return self.status()
            if time.monotonic() < self.next_refresh:
                raise BillingError('Azure was checked recently. Wait one minute before refreshing again.')
            if getattr(self, 'read_error', False):
                raise BillingError(self.error)
            self.refreshing = True
            self.error = None
            self.last_attempt = stamp()
            self.next_refresh = time.monotonic() + COOLDOWN
            self.thread = threading.Thread(target=self._run, daemon=True, name='azure-billing')
            self.thread.start()
            return self.status()

    def _request(self, http, token, url, method='GET', body=None, expected_path=None):
        try:
            return self._read_response(http, token, url, method, body, expected_path)
        except httpx.HTTPError:
            raise BillingError('Azure billing could not be reached. Check the network and try later; no automatic retry was made.') from None

    def _read_response(self, http, token, url, method='GET', body=None, expected_path=None):
        if self.deadline and time.monotonic() > self.deadline:
            raise BillingError('Azure billing refresh reached its time limit. No partial total was saved.')
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.netloc != 'management.azure.com' or parsed.fragment
                or (expected_path and parsed.path.lower() != expected_path.lower())):
            raise BillingError('Azure returned an unexpected billing continuation URL. Nothing was followed.')
        headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
        with http.stream(method, url, headers=headers, json=body) as response:
            if response.status_code != 200:
                code = response.status_code
                if code == 403:
                    raise BillingError('Azure denied billing access (403). Cost Management Reader is needed for subscription costs; billing-profile Reader is needed for credits. No permissions were changed.')
                if code == 401:
                    raise BillingError('Azure billing rejected this app access (401). Check billing permissions and the subscription tenant; model access alone does not grant billing access.')
                if code == 429:
                    raise BillingError('Azure billing is rate-limited (429). Try later; no automatic retry was made.')
                if code in {400, 404, 405, 422}:
                    raise BillingError(f'Azure could not provide this billing dataset (HTTP {code}). The offer or scope may not support it. Check the Azure or Sponsorship portal.')
                raise BillingError(f'Azure billing is temporarily unavailable (HTTP {code}). Previous snapshots are unchanged.')
            content = bytearray()
            for chunk in response.iter_bytes():
                if self.deadline and time.monotonic() > self.deadline:
                    raise BillingError('Azure billing refresh reached its time limit. No partial total was saved.')
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    raise BillingError('Azure billing response exceeded the local limit. No partial total was saved.')
            try:
                result = json.loads(content, parse_float=Decimal,
                                    parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            except (ValueError, UnicodeError):
                raise BillingError('Azure returned unreadable billing data. No partial total was saved.') from None

    def _pages(self, http, token, path, method='GET', body=None, query=False):
        url, seen, pages = ARM + path, set(), []
        expected = urlsplit(url).path
        while url:
            if url in seen or len(pages) >= MAX_PAGES:
                raise BillingError('Azure billing pagination was incomplete. No partial total was saved.')
            seen.add(url)
            page = self._request(http, token, url, method, body, expected)
            pages.append(page)
            url = object_data(page.get('properties', {}) if query else page).get('nextLink')
            if url is not None and not isinstance(url, str):
                raise BillingError('Azure returned invalid billing pagination.')
        return pages

    def _list(self, http, token, path):
        result = []
        for page in self._pages(http, token, path):
            if not isinstance(page.get('value'), list) or not all(isinstance(row, dict) for row in page['value']):
                raise BillingError('Azure returned an incomplete billing list. No total was saved.')
            result.extend(page['value'])
        return result

    def _cost(self, http, token, sub, start, end, resource=None):
        dataset = {'granularity': 'Daily', 'aggregation': {'totalCost': {'name': 'Cost', 'function': 'Sum'}},
                   'grouping': [{'type': 'Dimension', 'name': 'ServiceName'}]}
        if resource:
            project = urlsplit(self.endpoint).path.rstrip('/').split('/')[-1]
            dataset['filter'] = {'dimensions': {'name': 'ResourceId', 'operator': 'In',
                                  'values': [resource['id'], resource['id'] + '/projects/' + project]}}
        body = {'type': 'ActualCost', 'timeframe': 'Custom', 'timePeriod': {'from': stamp(start), 'to': stamp(end)}, 'dataset': dataset}
        pages = self._pages(http, token, f'/subscriptions/{sub}/providers/Microsoft.CostManagement/query?api-version=2023-03-01',
                            'POST', body, query=True)
        return parse_cost(pages, start, end)

    def _resource(self, http, token, sub):
        account_name = (urlsplit(self.endpoint).hostname or '').split('.')[0]
        endpoint_host = urlsplit(self.endpoint).hostname
        rows = self._list(http, token, f'/subscriptions/{sub}/providers/Microsoft.CognitiveServices/accounts?api-version=2024-10-01')
        def matches_endpoint(row):
            props = row.get('properties', {})
            if not isinstance(props, dict) or not isinstance(props.get('endpoints') or {}, dict):
                raise BillingError('Azure returned invalid Foundry resource details.')
            names = [row.get('name', ''), props.get('customSubDomainName', '')]
            endpoints = [props.get('endpoint', ''), *(props.get('endpoints') or {}).values()]
            return (any(str(name).lower() == account_name.lower() for name in names) or
                    any(isinstance(value, str) and urlsplit(value).hostname == endpoint_host for value in endpoints))
        matches = [row for row in rows if matches_endpoint(row)]
        if len(matches) != 1:
            raise BillingError('The configured Foundry account was not uniquely found in this subscription. Foundry-only costs are unavailable.')
        row = matches[0]
        ident = row.get('id', '')
        if not re.fullmatch(r'/subscriptions/' + re.escape(sub) + r'/resourceGroups/[^/?#\\]+/providers/Microsoft.CognitiveServices/accounts/[^/?#\\]+', ident, re.I):
            raise BillingError('Azure returned an unexpected Foundry resource identifier.')
        return {'id': ident, 'name': clean_text(row.get('name'))}

    def _credits(self, http, token, sub):
        billing = self._request(http, token, ARM + f'/subscriptions/{sub}/providers/Microsoft.Billing/billingProperty/default?api-version=2024-04-01')
        props = object_data(billing.get('properties', {}))
        profile = props.get('billingProfileId')
        if not isinstance(profile, str) or not PROFILE.fullmatch(profile):
            raise BillingError('Azure did not provide a supported MCA billing profile for this subscription. Check the portal, or record its balance manually.')
        lots = self._list(http, token, profile + '/providers/Microsoft.Consumption/lots?api-version=2024-08-01')
        result = parse_credits(lots)
        result['scope_label'] = clean_text(props.get('billingProfileDisplayName')) or 'Billing profile linked to the selected subscription'
        return result

    @staticmethod
    def _failed(previous, message):
        result = copy.deepcopy(previous or empty_section())
        result.update(status='error', message=message + (' Showing a previous snapshot; it is not current.' if result.get('updated_at') else ''))
        return result

    def _run(self):
        self.deadline = time.monotonic() + 180
        try:
            credential = self.credential()
            if credential is None:
                raise BillingError('Connect Azure before refreshing billing. Local usage and manual balances remain available.')
            try:
                token = credential.get_token(ARM + '/.default').token
            except Exception:
                raise BillingError('Could not authenticate to Azure billing. Reconnect Azure; no credentials or permissions were changed.') from None
            with self.http_factory() as http:
                raw = self._list(http, token, '/subscriptions?api-version=2022-12-01')
                subscriptions = []
                for row in raw:
                    try:
                        sub = str(UUID(row['subscriptionId']))
                    except (ValueError, KeyError, AttributeError):
                        raise BillingError('Azure returned an invalid subscription identifier.') from None
                    if sub not in {item['id'] for item in subscriptions}:
                        subscriptions.append({'id': sub, 'name': clean_text(row.get('displayName')) or sub,
                                              'offer': clean_text(object_data(row.get('subscriptionPolicies', {})).get('quotaId'))})
                with self.lock:
                    self.data['subscriptions'] = subscriptions
                    if not self.data['subscription_id'] and len(subscriptions) == 1:
                        self.data['subscription_id'] = subscriptions[0]['id']
                    sub = self.data['subscription_id']
                    self._save()
                if not subscriptions:
                    raise BillingError('No subscriptions are visible to this app identity. This does not mean you have no credits. Ask your Azure administrator for read access or use the portal balance record.')
                selected = next((row for row in subscriptions if row['id'] == sub), None)
                if selected is None:
                    raise BillingError('Choose an accessible subscription, then refresh Azure again.')
                with self.lock:
                    old = copy.deepcopy(self.data['snapshots'].get(sub, {}))
                end = now()
                start = end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                sponsorship = 'sponsor' in selected['offer'].lower()
                if sponsorship:
                    message = 'This Azure Sponsorship offer is not supported by standard Cost Management. Open the Sponsorship portal and record its reported amounts below.'
                    cost = self._failed(old.get('cost'), message)
                    credits = self._failed(old.get('credits'), message)
                else:
                    try:
                        cost = self._cost(http, token, sub, start, end)
                    except BillingError as error:
                        cost = self._failed(old.get('cost'), str(error))
                    try:
                        resource = self._resource(http, token, sub)
                        foundry = self._cost(http, token, sub, start, end, resource)
                        foundry['resource_name'] = resource['name']
                        foundry['message'] += ' Only charges on the configured Foundry account/project resource are included; related storage, search, and separate resources may be excluded.'
                    except BillingError as error:
                        foundry = self._failed(old.get('cost', {}).get('foundry'), str(error))
                    cost['foundry'] = foundry
                    try:
                        credits = self._credits(http, token, sub)
                    except BillingError as error:
                        credits = self._failed(old.get('credits'), str(error))
                with self.lock:
                    self.data['snapshots'][sub] = {'cost': cost, 'credits': credits}
                    self._save()
        except BillingError as error:
            with self.lock:
                self.error = str(error)
        except Exception:
            with self.lock:
                self.error = 'Azure billing could not be refreshed. Check the connection or portal; no missing amount has been treated as zero.'
        finally:
            with self.lock:
                self.refreshing = False
