import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import test, { after, before } from "node:test";

const root = fileURLToPath(new URL("../", import.meta.url));
let backend;
let nextProcess;
let baseUrl;
let streamFinished = false;
let receivedCookie = "";
let conversationStreamFinished = false;
let receivedConversationCookie = "";

function listen(server, port = 0) {
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      resolve(server.address().port);
    });
  });
}

async function unusedPort() {
  const server = createServer();
  const port = await listen(server);
  await new Promise((resolve, reject) =>
    server.close((error) => (error ? reject(error) : resolve()))
  );
  return port;
}

async function waitForFrontend() {
  const deadline = Date.now() + 60_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(baseUrl);
      if (response.ok) return;
    } catch {
      await delay(200);
      continue;
    }
    await delay(200);
  }
  throw new Error("Next.js dev server did not become ready.");
}

before(async () => {
  backend = createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname === "/api/v1/auth/login") {
      response.writeHead(200, {
        "content-type": "application/json",
        "set-cookie":
          "cadral_access_token=proxy-test; Path=/; HttpOnly; Secure; SameSite=Lax",
      });
      response.end(JSON.stringify({ user: { role: "admin" } }));
      return;
    }
    if (url.pathname === "/api/v1/auth/me") {
      receivedCookie = request.headers.cookie ?? "";
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ role: "admin" }));
      return;
    }
    if (url.pathname === "/api/v1/chat/conversation-1/replies") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(
        JSON.stringify({
          items: [{ id: "reply-1", text: "Approved reply", status: "queued" }],
        })
      );
      return;
    }
    if (
      url.pathname ===
      "/api/v1/chat/conversation-1/replies/reply-1/ack"
    ) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ message_id: "reply-1", idempotent: false }));
      return;
    }
    if (url.pathname === "/api/v1/chat/stream") {
      streamFinished = false;
      response.writeHead(200, {
        "content-type": "text/event-stream",
        "cache-control": "no-cache",
        "x-accel-buffering": "no",
      });
      response.flushHeaders();
      response.write('event: token\ndata: {"token":"first"}\n\n');
      const timer = setTimeout(() => {
        streamFinished = true;
        response.end('event: done\ndata: {"message_id":"reply-1"}\n\n');
      }, 800);
      response.on("close", () => clearTimeout(timer));
      return;
    }
    if (url.pathname === "/api/v1/conversations/stream") {
      receivedConversationCookie = request.headers.cookie ?? "";
      conversationStreamFinished = false;
      response.writeHead(200, {
        "content-type": "text/event-stream",
        "cache-control": "no-cache",
        "x-accel-buffering": "no",
      });
      response.flushHeaders();
      response.write('event: conversation\ndata: {"id":"conversation-1"}\n\n');
      const timer = setTimeout(() => {
        conversationStreamFinished = true;
        response.end();
      }, 800);
      response.on("close", () => clearTimeout(timer));
      return;
    }
    if (url.pathname === "/health") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ status: "ok", db: "connected" }));
      return;
    }
    response.writeHead(404);
    response.end();
  });

  const backendPort = await listen(backend);
  const backendInternalUrl = `http://127.0.0.1:${backendPort}`;
  const frontendPort = await unusedPort();
  nextProcess = spawn(
    process.execPath,
    [
      join(root, "node_modules", "next", "dist", "bin", "next"),
      "dev",
      "--hostname",
      "127.0.0.1",
      "--port",
      String(frontendPort),
    ],
    {
      cwd: root,
      env: {
        ...process.env,
        BACKEND_INTERNAL_URL: backendInternalUrl,
        NEXT_TELEMETRY_DISABLED: "1",
      },
      stdio: "ignore",
    }
  );
  baseUrl = `http://127.0.0.1:${frontendPort}`;
  await waitForFrontend();
});

after(async () => {
  if (nextProcess && nextProcess.exitCode === null) {
    const exited = new Promise((resolve) => nextProcess.once("exit", resolve));
    nextProcess.kill();
    await Promise.race([exited, delay(10_000)]);
    if (nextProcess.exitCode === null) nextProcess.kill("SIGKILL");
  }
  if (backend?.listening) {
    backend.closeAllConnections();
    await new Promise((resolve, reject) =>
      backend.close((error) => (error ? reject(error) : resolve()))
    );
  }
});

test(
  "same-origin proxy forwards cookies, streams chat, and serves queued replies",
  { timeout: 90_000 },
  async () => {
    const login = await fetch(`${baseUrl}/api/v1/auth/login`, {
      method: "POST",
    });
    assert.equal(login.status, 200);
    const setCookie = login.headers.get("set-cookie") ?? "";
    assert.match(setCookie, /HttpOnly/i);
    assert.match(setCookie, /Secure/i);
    assert.match(setCookie, /SameSite=Lax/i);

    const currentUser = await fetch(`${baseUrl}/api/v1/auth/me`, {
      headers: { cookie: "cadral_access_token=proxy-test" },
    });
    assert.equal(currentUser.status, 200);
    assert.equal(receivedCookie, "cadral_access_token=proxy-test");

    const stream = await fetch(`${baseUrl}/api/v1/chat/stream`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ channel: "web", text: "Hello" }),
    });
    assert.equal(stream.status, 200);
    assert.match(stream.headers.get("content-type") ?? "", /text\/event-stream/);
    assert.equal(stream.headers.get("x-accel-buffering"), "no");
    const reader = stream.body.getReader();
    try {
      const firstChunk = await reader.read();
      assert.equal(
        streamFinished,
        false,
        "proxy buffered the stream to completion"
      );
      assert.match(new TextDecoder().decode(firstChunk.value), /"first"/);
      let finalText = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        finalText += new TextDecoder().decode(value);
      }
      assert.match(finalText, /"reply-1"/);
    } finally {
      await reader.cancel();
    }

    const conversationStream = await fetch(
      `${baseUrl}/api/v1/conversations/stream?conversation_id=conversation-1`,
      {
        headers: {
          accept: "text/event-stream",
          cookie: "cadral_access_token=proxy-test",
        },
      }
    );
    assert.equal(conversationStream.status, 200);
    assert.equal(
      conversationStream.headers.get("x-accel-buffering"),
      "no"
    );
    assert.equal(receivedConversationCookie, "cadral_access_token=proxy-test");
    const conversationReader = conversationStream.body.getReader();
    try {
      const firstChunk = await conversationReader.read();
      assert.equal(
        conversationStreamFinished,
        false,
        "conversation proxy buffered the SSE stream to completion"
      );
      assert.match(new TextDecoder().decode(firstChunk.value), /conversation-1/);
    } finally {
      await conversationReader.cancel();
    }

    const queued = await fetch(
      `${baseUrl}/api/v1/chat/conversation-1/replies`
    );
    assert.deepEqual((await queued.json()).items[0], {
      id: "reply-1",
      text: "Approved reply",
      status: "queued",
    });
    const acknowledged = await fetch(
      `${baseUrl}/api/v1/chat/conversation-1/replies/reply-1/ack`,
      { method: "POST" }
    );
    assert.equal(acknowledged.status, 200);
    assert.equal((await acknowledged.json()).message_id, "reply-1");

    const health = await fetch(`${baseUrl}/health`);
    assert.deepEqual(await health.json(), { status: "ok", db: "connected" });
    for (const path of ["/docs", "/redoc", "/openapi.json"]) {
      assert.equal((await fetch(`${baseUrl}${path}`)).status, 404);
    }
  }
);
