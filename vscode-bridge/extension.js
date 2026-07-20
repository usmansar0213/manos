const http = require("http");
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

let server;
let currentPort;

function getConfig() {
  const config = vscode.workspace.getConfiguration("manosBridge");
  return {
    port: config.get("port", 8787),
    token: config.get("token", "") || process.env.MANOS_VSCODE_BRIDGE_TOKEN || "",
  };
}

function sendJson(response, statusCode, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
  });
  response.end(body);
}

function isAuthorized(request, token) {
  if (!token) return true;
  return request.headers.authorization === `Bearer ${token}`;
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
  const folders = vscode.workspace.workspaceFolders || [];
  return {
    folders: folders.map((folder) => ({
      name: folder.name,
      uri: folder.uri.toString(),
      fsPath: folder.uri.fsPath,
    })),
    workspaceName: vscode.workspace.name || null,
  };
}

function diagnosticsPayload() {
  const entries = vscode.languages.getDiagnostics();
  const diagnostics = [];

  for (const [uri, items] of entries) {
    for (const item of items) {
      diagnostics.push({
        file: uri.fsPath,
        severity: item.severity,
        message: item.message,
        source: item.source || null,
        code: item.code ? String(item.code) : null,
        range: {
          startLine: item.range.start.line + 1,
          startCharacter: item.range.start.character + 1,
          endLine: item.range.end.line + 1,
          endCharacter: item.range.end.character + 1,
        },
      });
    }
  }

  return { diagnostics, count: diagnostics.length };
}

async function languageModelStatusPayload() {
  if (!vscode.lm || typeof vscode.lm.selectChatModels !== "function") {
    return {
      available: false,
      error: "VS Code Language Model API is not available in this VS Code session.",
    };
  }

  const models = await vscode.lm.selectChatModels({ vendor: "copilot" });
  const model = models[0] || (await vscode.lm.selectChatModels({}))[0];
  if (!model) {
    return {
      available: false,
      error: "No VS Code chat language model is available. Sign in to GitHub Copilot and enable chat models.",
    };
  }

  return {
    available: true,
    model: {
      id: model.id,
      name: model.name,
      vendor: model.vendor,
      family: model.family,
    },
  };
}

function workspaceRootPath() {
  const folders = vscode.workspace.workspaceFolders || [];
  return folders[0]?.uri.fsPath || null;
}

function resolveWorkspaceFile(file) {
  const root = workspaceRootPath();
  if (!root) {
    throw new Error("No workspace folder is open in VS Code.");
  }

  const target = path.isAbsolute(file) ? path.normalize(file) : path.resolve(root, file);
  const relative = path.relative(root, target);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    throw new Error("File path must stay inside the active workspace.");
  }

  return target;
}

async function openFilePayload(url) {
  const file = url.searchParams.get("file");
  if (!file) {
    return { ok: false, error: "Missing file query parameter." };
  }

  const document = await vscode.workspace.openTextDocument(resolveWorkspaceFile(file));
  await vscode.window.showTextDocument(document, { preview: false });
  return { ok: true, file };
}

async function writeFilePayload(request) {
  const body = await readJsonBody(request);
  const file = String(body.file || "").trim();
  const content = String(body.content || "");
  const open = body.open !== false;
  if (!file) {
    return { ok: false, error: "Missing file in JSON body." };
  }

  const target = resolveWorkspaceFile(file);
  const uri = vscode.Uri.file(target);
  await vscode.workspace.fs.createDirectory(vscode.Uri.file(path.dirname(target)));
  await vscode.workspace.fs.writeFile(uri, Buffer.from(content, "utf8"));
  if (open) {
    const document = await vscode.workspace.openTextDocument(uri);
    await vscode.window.showTextDocument(document, { preview: false });
  }
  return { ok: true, file: target, relativeFile: path.relative(workspaceRootPath(), target) };
}

function resolveLocalFolder(folder) {
  const target = path.normalize(String(folder || "").trim());
  if (!target) {
    throw new Error("Missing folder in JSON body.");
  }
  if (!path.isAbsolute(target)) {
    throw new Error("Folder path must be absolute.");
  }
  if (!fs.existsSync(target) || !fs.statSync(target).isDirectory()) {
    throw new Error("Folder path does not exist or is not a directory.");
  }
  return target;
}

async function openFolderPayload(request) {
  const body = await readJsonBody(request);
  const folder = resolveLocalFolder(body.folder);
  const mode = String(body.mode || "add-to-workspace");
  const uri = vscode.Uri.file(folder);

  if (mode === "open-window") {
    await vscode.commands.executeCommand("vscode.openFolder", uri, Boolean(body.newWindow));
    return { ok: true, folder, mode };
  }

  const folders = vscode.workspace.workspaceFolders || [];
  const alreadyOpen = folders.some((item) => path.normalize(item.uri.fsPath).toLowerCase() === folder.toLowerCase());
  if (!alreadyOpen) {
    const updated = vscode.workspace.updateWorkspaceFolders(folders.length, 0, {
      uri,
      name: path.basename(folder) || folder,
    });
    if (!updated) {
      throw new Error("VS Code rejected the workspace folder update.");
    }
  }

  return { ok: true, folder, mode: "add-to-workspace", alreadyOpen, workspace: workspacePayload() };
}

async function agentChatPayload(request) {
  if (!vscode.lm || typeof vscode.lm.selectChatModels !== "function") {
    return { ok: false, error: "VS Code Language Model API is not available in this VS Code session." };
  }

  const body = await readJsonBody(request);
  const prompt = String(body.message || "").trim();
  if (!prompt) {
    return { ok: false, error: "Missing message in JSON body." };
  }

  const models = await vscode.lm.selectChatModels({ vendor: "copilot" });
  const model = models[0] || (await vscode.lm.selectChatModels({}))[0];
  if (!model) {
    return { ok: false, error: "No VS Code chat language model is available. Sign in to GitHub Copilot and enable chat models." };
  }

  const messages = [
    vscode.LanguageModelChatMessage.User(
      `You are the reasoning engine for ManOs inside VS Code. Answer concisely and focus on the active workspace when relevant.\n\nUser request:\n${prompt}`,
    ),
  ];
  const response = await model.sendRequest(messages, {}, new vscode.CancellationTokenSource().token);
  let text = "";
  for await (const fragment of response.text) {
    text += fragment;
  }

  return {
    ok: true,
    model: {
      id: model.id,
      name: model.name,
      vendor: model.vendor,
      family: model.family,
    },
    text: text.trim(),
  };
}

async function handleRequest(request, response, token) {
  if (!isAuthorized(request, token)) {
    sendJson(response, 401, { ok: false, error: "Unauthorized" });
    return;
  }

  const url = new URL(request.url || "/", `http://${request.headers.host || "127.0.0.1"}`);

  try {
    if (request.method === "GET" && url.pathname === "/status") {
      const languageModel = await languageModelStatusPayload();
      sendJson(response, 200, {
        ok: true,
        bridge: "manos-vscode-bridge",
        port: currentPort,
        vscodeVersion: vscode.version,
        agentConnected: languageModel.available,
        languageModel,
        model: languageModel.model || null,
        workspace: workspacePayload(),
      });
      return;
    }

    if (request.method === "GET" && url.pathname === "/workspace") {
      sendJson(response, 200, { ok: true, ...workspacePayload() });
      return;
    }

    if (request.method === "GET" && url.pathname === "/diagnostics") {
      sendJson(response, 200, { ok: true, ...diagnosticsPayload() });
      return;
    }

    if (request.method === "POST" && url.pathname === "/open-file") {
      sendJson(response, 200, await openFilePayload(url));
      return;
    }

    if (request.method === "POST" && url.pathname === "/write-file") {
      sendJson(response, 200, await writeFilePayload(request));
      return;
    }

    if (request.method === "POST" && url.pathname === "/open-folder") {
      sendJson(response, 200, await openFolderPayload(request));
      return;
    }

    if (request.method === "POST" && url.pathname === "/agent-chat") {
      sendJson(response, 200, await agentChatPayload(request));
      return;
    }

    sendJson(response, 404, { ok: false, error: "Not found" });
  } catch (error) {
    sendJson(response, 500, { ok: false, error: error.message || String(error) });
  }
}

function stopServer() {
  if (server) {
    server.close();
    server = undefined;
  }
}

function startServer() {
  stopServer();
  const { port, token } = getConfig();
  currentPort = port;
  server = http.createServer((request, response) => {
    handleRequest(request, response, token);
  });
  server.listen(port, "127.0.0.1", () => {
    console.log(`ManOs VS Code bridge listening on http://127.0.0.1:${port}`);
  });
  server.on("error", (error) => {
    vscode.window.showErrorMessage(`ManOs bridge failed: ${error.message}`);
  });
}

function activate(context) {
  startServer();

  context.subscriptions.push(
    vscode.commands.registerCommand("manosBridge.restart", () => {
      startServer();
      vscode.window.showInformationMessage(`ManOs bridge restarted on port ${currentPort}.`);
    }),
    vscode.commands.registerCommand("manosBridge.status", () => {
      vscode.window.showInformationMessage(`ManOs bridge is listening on http://127.0.0.1:${currentPort}.`);
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("manosBridge")) {
        startServer();
      }
    }),
    { dispose: stopServer },
  );
}

function deactivate() {
  stopServer();
}

module.exports = { activate, deactivate };
