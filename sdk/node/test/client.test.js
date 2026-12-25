const http = require('http');
const { SafetyProxyClient, ToolCallBlockedError } = require('../dist');

let server, client, answer, received;

beforeAll((done) => {
  server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (chunk) => (body += chunk));
    req.on('end', () => {
      received = { url: req.url, body: JSON.parse(body) };
      res.writeHead(answer.status, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(answer.body));
    });
  });
  server.listen(0, '127.0.0.1', () => {
    client = new SafetyProxyClient({
      proxyUrl: `http://127.0.0.1:${server.address().port}`,
      agentId: 'a1',
    });
    done();
  });
});

afterAll((done) => {
  server.close(done);
});

test('an allowed call runs the wrapped tool', async () => {
  answer = { status: 200, body: { allow: true, decision: 'allow', reason: null } };
  const double = client.wrapTool('math', 'double', ({ n }) => n * 2);
  expect(await double({ n: 4 })).toBe(8);
  expect(received.url).toBe('/v1/invoke');
  expect(received.body).toMatchObject({ agent_id: 'a1', tool: 'math', op: 'double', args: { n: 4 } });
});

test.each([
  [200, { allow: false, decision: 'deny', reason: 'DSL:pii:ssn', rules_hit: ['pii:ssn'] }],
  [200, { decision: 'allow' }],
  [403, { message: "Tool 'math' is not allowed" }],
])('a %i answer of %j never runs the tool', async (status, body) => {
  answer = { status, body };
  const tool = jest.fn();
  await expect(client.wrapTool('math', 'double', tool)({ n: 4 })).rejects.toBeInstanceOf(
    ToolCallBlockedError
  );
  expect(tool).not.toHaveBeenCalled();
});

test('a server error is not an allow', async () => {
  answer = { status: 500, body: {} };
  await expect(client.invokeTool('math', 'double', {})).rejects.toThrow();
});
