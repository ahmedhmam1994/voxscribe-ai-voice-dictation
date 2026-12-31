// Runs the real functions/api/activate.js against an in-memory Redis and a throwaway key pair.
// Started by tests/test_activation_server.py, or: node --test tests/activate.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";

const { publicKey, privateKey } = await crypto.subtle.generateKey({ name: "Ed25519" }, true, ["sign", "verify"]);
const publicHex = Buffer.from(await crypto.subtle.exportKey("raw", publicKey)).toString("hex");
const source = readFileSync(new URL("../functions/api/activate.js", import.meta.url), "utf8");
const patched = source.replace(/PUBLIC_KEY_HEX = "[0-9a-f]+"/, `PUBLIC_KEY_HEX = "${publicHex}"`);
assert.notEqual(patched, source);
const { onRequest, verifyLicenseKey } = await import(
  "data:text/javascript;base64," + Buffer.from(patched).toString("base64")
);

function base32(bytes) {
  const bits = [...bytes].map((b) => b.toString(2).padStart(8, "0")).join("");
  return bits.match(/.{1,5}/g).map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[parseInt(c.padEnd(5, "0"), 2)]).join("");
}

const id = crypto.getRandomValues(new Uint8Array(8));
const signature = new Uint8Array(await crypto.subtle.sign({ name: "Ed25519" }, privateKey, id));
const key = base32([...id, ...signature]);
const licenseId = Buffer.from(id).toString("hex");

let store, cancelled, failOn;
beforeEach(() => {
  store = new Map();
  cancelled = new Set();
  failOn = null;
});

// Upstash takes a command as the POST body, or in the address, where "." and ".." get lost.
globalThis.fetch = async (url, { body } = {}) => {
  const [name, ...args] = body
    ? JSON.parse(body)
    : new URL(url).pathname.slice(1).split("/").map(decodeURIComponent);
  if (name === failOn) return Response.json({ error: "down" });
  let result = null;
  if (name === "get") result = store.get(args[0]) ?? null;
  else if (name === "sismember") result = args[0] === "cancelled_licenses" && cancelled.has(args[1]) ? 1 : 0;
  else if (name === "set") {
    if (args[2] !== "NX" || !store.has(args[0])) {
      store.set(args[0], args[1]);
      result = "OK";
    }
  } else if (name === "eval") result = store.get(args[2]) === args[3] ? Number(store.delete(args[2])) : 0;
  else throw new Error(`unexpected command ${name}`);
  return Response.json({ result });
};

const env = { UPSTASH_REDIS_REST_URL: "https://redis.test", UPSTASH_REDIS_REST_TOKEN: "t" };
async function call(hardware_id, extra = {}) {
  const request = new Request("https://site.test/api/activate", {
    method: "POST",
    body: JSON.stringify({ key, hardware_id, ...extra }),
  });
  const response = await onRequest({ request, env });
  return { status: response.status, ...(await response.json()) };
}

test("the test key is valid", async () => assert.equal(await verifyLicenseKey(key), licenseId));

test("a normal key still activates on two PCs and two phones", async () => {
  assert.equal((await call("pc1")).message, "activated");
  assert.equal((await call("pc2")).message, "activated");
  assert.equal((await call("pc1")).message, "already_this_device");
  assert.equal((await call("pc3")).status, 409);
  assert.equal((await call("phone1", { platform: "android" })).message, "activated");
  assert.equal((await call("phone2", { platform: "android" })).message, "activated");
  assert.equal((await call("phone3", { platform: "android" })).status, 409);
});

test("an odd device id can't take over or free another device's slot", async () => {
  await call("pc1");
  await call("pc2");
  for (const odd of [".", "..", "NX", "./NX", "a/../pc1"]) {
    assert.equal((await call(odd)).status, 409, odd);
    assert.equal((await call(odd, { action: "deactivate" })).message, "not_active_here", odd);
  }
  assert.equal(store.get(`license:${licenseId}`), "pc1");
  assert.equal(store.get(`license:${licenseId}:2`), "pc2");
});

test("a cancelled key can't activate and claims nothing", async () => {
  cancelled.add(licenseId);
  for (const extra of [{}, { platform: "android" }]) {
    const reply = await call("pc1", extra);
    assert.equal(reply.status, 410);
    assert.equal(reply.ok, false);
    assert.match(reply.message, /cancelled.*hello@voxscribe\.dev/);
  }
  assert.equal(store.size, 0);
});

test("a device that already holds a cancelled key keeps it, a new one is refused", async () => {
  await call("pc1");
  cancelled.add(licenseId);
  assert.equal((await call("pc1")).message, "already_this_device");
  assert.equal((await call("pc2")).status, 410);
  assert.equal((await call("pc1", { action: "deactivate" })).message, "deactivated");
});

test("a restored key activates again", async () => {
  cancelled.add(licenseId);
  await call("pc1");
  cancelled.delete(licenseId);
  assert.equal((await call("pc1")).message, "activated");
});

test("another key on the list changes nothing", async () => {
  cancelled.add("0011223344556677");
  assert.equal((await call("pc1")).message, "activated");
});

test("a storage failure gives the server error, not an activation", async () => {
  failOn = "sismember";
  assert.equal((await call("pc1")).status, 500);
  assert.equal(store.size, 0);
});

test("a made-up key still gets the reply the daily check looks for", async () => {
  const reply = await call("ci-probe", { key: "x" });
  assert.equal(reply.status, 400);
  assert.match(reply.message, /isn't valid/);
});
