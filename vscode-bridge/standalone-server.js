const http = require("http");
const fs = require("fs");
const path = require("path");
const { spawn } = require("child_process");

const port = Number(process.env.MANOS_VSCODE_BRIDGE_PORT || 8787);
const workspaceRoot = path.resolve(process.env.MANOS_WORKSPACE_ROOT || path.join(__dirname, ".."));

function sendJson(response, statusCode, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
  });
  response.end(body);
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    let body = "";
    request.on("data", (chunk) => {
      body += chunk;
      if (body.length > 1024 * 1024) {
        request.destroy();
        reject(new Error("Request body is too large."));
      }
    });
    request.on("end", () => {
      if (!body.trim()) {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(body));
      } catch (error) {
        reject(new Error(`Invalid JSON body: ${error.message}`));
      }
    });
    request.on("error", reject);
  });
}

function workspacePayload() {
  return {
    folders: [
      {
        name: path.basename(workspaceRoot) || "workspace",
        uri: `file:///${workspaceRoot.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "$1%3A")}`,
        fsPath: workspaceRoot,
      },
    ],
    workspaceName: path.basename(workspaceRoot) || null,
  };
}

function resolveWorkspacePath(file) {
  const target = path.isAbsolute(file) ? path.normalize(file) : path.resolve(workspaceRoot, file);
  const relative = path.relative(workspaceRoot, target);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    throw new Error("File path must stay inside the active workspace.");
  }
  return target;
}

function launchCode(args) {
  const codeCmd = process.env.MANOS_CODE_CMD || path.join(process.env.LOCALAPPDATA || "", "Programs", "Microsoft VS Code", "bin", "code.cmd");
  const child = spawn(codeCmd, args, {
    detached: true,
    stdio: "ignore",
    shell: true,
  });
  child.unref();
}

async function handleRequest(request, response) {
  const url = new URL(request.url || "/", `http://${request.headers.host || "127.0.0.1"}`);
  try {
    if (request.method === "GET" && url.pathname === "/status") {
      sendJson(response, 200, {
        ok: true,
        bridge: "manos-vscode-bridge-standalone",
        mode: "standalone",
        port,
        workspace: workspacePayload(),
        note: "VS Code extension host HTTP bridge is unavailable; using local standalone bridge.",
      });
      return;
    }

    if (request.method === "GET" && url.pathname === "/workspace") {
      sendJson(response, 200, { ok: true, ...workspacePayload() });
      return;
    }

    if (request.method === "GET" && url.pathname === "/diagnostics") {
      sendJson(response, 200, {
        ok: true,
        diagnostics: [],
        count: 0,
        note: "Diagnostics require the VS Code extension host bridge.",
      });
      return;
    }

    if (request.method === "POST" && url.pathname === "/open-file") {
      const file = url.searchParams.get("file");
      if (!file) {
        sendJson(response, 400, { ok: false, error: "Missing file query parameter." });
        return;
      }
      const target = resolveWorkspacePath(file);
      launchCode(["--reuse-window", target]);
      sendJson(response, 200, { ok: true, file: target, mode: "standalone" });
      return;
    }

    if (request.method === "POST" && url.pathname === "/write-file") {
      const body = await readJsonBody(request);
      const file = String(body.file || "").trim();
      const content = String(body.content || "");
      if (!file) {
        sendJson(response, 400, { ok: false, error: "Missing file in JSON body." });
        return;
      }
      const target = resolveWorkspacePath(file);
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.writeFileSync(target, content, "utf8");
      if (body.open !== false) launchCode(["--reuse-window", target]);
      sendJson(response, 200, { ok: true, file: target, relativeFile: path.relative(workspaceRoot, target), mode: "standalone" });
      return;
    }

    if (request.method === "POST" && url.pathname === "/open-folder") {
      const body = await readJsonBody(request);
      const folder = path.resolve(String(body.folder || "").trim());
      if (!fs.existsSync(folder) || !fs.statSync(folder).isDirectory()) {
        sendJson(response, 400, { ok: false, error: "Folder path does not exist or is not a directory." });
        return;
      }
      launchCode(["--reuse-window", folder]);
      sendJson(response, 200, { ok: true, folder, mode: "standalone" });
      return;
    }

    if (request.method === "POST" && url.pathname === "/agent-chat") {
      sendJson(response, 200, {
        ok: false,
        error: "VS Code Agent/Copilot requires the VS Code extension host bridge. Standalone bridge only provides status/workspace/file operations.",
      });
      return;
    }

    sendJson(response, 404, { ok: false, error: "Not found" });
  } catch (error) {
    sendJson(response, 500, { ok: false, error: error.message || String(error) });
  }
}

const server = http.createServer(handleRequest);
server.listen(port, "127.0.0.1", () => {
  console.log(`ManOs standalone VS Code bridge listening on http://127.0.0.1:${port}`);
});
