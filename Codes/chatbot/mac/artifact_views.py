"""Bounded, inert previews and immutable revision restoration."""
import difflib
import codecs
from pathlib import Path

TEXT = {'.txt', '.md', '.csv', '.json', '.yaml', '.yml', '.py', '.r', '.do', '.log', '.html', '.xml'}
PREVIEW_BYTES = 256 * 1024


def preview_artifact(store, artifact_id):
    metadata = store.artifact_metadata(artifact_id)
    result = {'artifact':metadata,'kind':'metadata','text':None,'truncated':False}
    if Path(metadata['path']).suffix.lower() in TEXT:
        with store.open_artifact(artifact_id) as (metadata, source):
            data = source.read(PREVIEW_BYTES + 1)
        try:
            truncated = len(data) > PREVIEW_BYTES
            decoder = codecs.getincrementaldecoder('utf-8-sig')()
            result.update(kind='text', text=decoder.decode(data[:PREVIEW_BYTES], final=not truncated), truncated=truncated)
        except UnicodeDecodeError:
            result['notice'] = 'Binary or non-UTF-8 content; use Download.'
    else:
        store.verify_artifact(artifact_id)
        result['notice'] = 'Preview unavailable for this format; use Download.'
    return result


def diff_artifacts(store, before, after):
    left, right = preview_artifact(store,before), preview_artifact(store,after)
    if left['artifact']['path'] != right['artifact']['path']:
        raise ValueError('Compare revisions of the same output path.')
    if any(item['kind'] != 'text' or item['truncated'] for item in (left,right)):
        return {'kind':'metadata','changed':left['artifact']['sha256']!=right['artifact']['sha256'],
                'notice':'Text diff is unavailable for binary or large files.'}
    changes = difflib.unified_diff(left['text'].splitlines(True),right['text'].splitlines(True),
        fromfile=f"revision {left['artifact']['revision']}", tofile=f"revision {right['artifact']['revision']}")
    parts, count = [], 0
    for line in changes:
        count += len(line)
        if count > PREVIEW_BYTES:
            return {'kind':'text','diff':''.join(parts),'truncated':True}
        parts.append(line)
    return {'kind':'text','diff':''.join(parts),'truncated':False}


def restore_revision(store, artifact_id):
    with store.open_artifact(artifact_id) as (metadata, source):
        return store.register_artifact_stream(metadata,source,source_scopes=metadata['source_scopes'],
            provenance={**metadata['provenance'],'restored_from':artifact_id})
