// Defense in depth, not a network sandbox. Playwright routing cannot pin DNS.
const dns = require('node:dns').promises;
const net = require('node:net');
const blocked = new net.BlockList();
for (const [address, prefix] of [['0.0.0.0',8],['10.0.0.0',8],['100.64.0.0',10],
  ['127.0.0.0',8],['169.254.0.0',16],['172.16.0.0',12],['192.168.0.0',16],
  ['192.0.0.0',24],['192.0.2.0',24],['198.18.0.0',15],['198.51.100.0',24],
  ['203.0.113.0',24],['224.0.0.0',4],['240.0.0.0',4]]) blocked.addSubnet(address,prefix,'ipv4');
// Node's BlockList also matches IPv4-mapped IPv6 against the IPv4 ranges above.
// Blocking the entire mapped range would block every ordinary IPv4 website.
for (const [address,prefix] of [['::',96],['64:ff9b::',96],
  ['fc00::',7],['fe80::',10],['ff00::',8],['2001:db8::',32],['2002::',16]]) blocked.addSubnet(address,prefix,'ipv6');

exports.default = async ({page}) => {
  const context = page.context();
  if (context.__folderChatGuard) return;
  context.__folderChatGuard = true;
  await context.route('**/*', async route => {
    try {
      const url = new URL(route.request().url());
      const host = url.hostname.replace(/^\[|\]$/g,'').toLowerCase().replace(/\.$/,'');
      if (!['http:','https:'].includes(url.protocol) || url.username || url.password ||
          host === 'localhost' || /\.(localhost|local|internal)$/.test(host)) return route.abort();
      const answers = net.isIP(host) ? [{address:host,family:net.isIP(host)}] :
        await dns.lookup(host, {all:true});
      if (!answers.length || answers.some(a => blocked.check(a.address,a.family === 6 ? 'ipv6' : 'ipv4'))) return route.abort();
      await route.continue();
    } catch { await route.abort().catch(() => {}); }
  });
  // No browser-to-local websocket bridge or file download channel in this version.
  await context.routeWebSocket('**/*', socket => socket.close());
};
