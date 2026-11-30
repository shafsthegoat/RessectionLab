// Send one command to a running frozen studio and print its reply:
//   node desktop/scripts/frozen-studio-client.mjs SOCKET '{"cmd":"capture","set":"x"}'
import net from 'node:net';
const [socketPath, json] = process.argv.slice(2);
if (!socketPath || !json) { console.error('usage: frozen-studio-client.mjs SOCKET JSON'); process.exit(2); }
JSON.parse(json);
const socket = net.createConnection(socketPath, () => socket.write(json.trim() + '\n'));
let buffer = '';
socket.on('data', chunk => {
  buffer += chunk;
  const newline = buffer.indexOf('\n');
  if (newline < 0) return;
  const reply = JSON.parse(buffer.slice(0, newline));
  console.log(JSON.stringify(reply, null, 1));
  socket.end();
  process.exit(reply.ok ? 0 : 1);
});
socket.on('error', error => { console.error(error.message); process.exit(1); });
