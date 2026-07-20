# ManOs VS Code Bridge

Local VS Code extension that exposes a small localhost-only HTTP bridge for the
ManOs backend.

## Development

1. Run `manos-app/launch-vscode-bridge.bat`, or open `manos-app/vscode-bridge` in VS Code.
2. Press `F5` and choose `Launch ManOs VS Code Bridge`.
3. The Extension Development Host opens and the bridge listens on `http://127.0.0.1:8787` by default.

Available bridge endpoints:

- `GET /status`
- `GET /workspace`
- `GET /diagnostics`
- `POST /open-file?file=C:\path\to\file`
- `POST /agent-chat` with JSON `{ "message": "..." }`

`/agent-chat` uses the VS Code Language Model API, so it requires GitHub Copilot
or another VS Code chat model to be available in the Extension Development Host.

Optional auth:

- Set VS Code setting `manosBridge.token`, or
- Set env var `MANOS_VSCODE_BRIDGE_TOKEN` before launching VS Code.

The backend uses `VSCODE_BRIDGE_URL` and `VSCODE_BRIDGE_TOKEN` from
`backend/.env`.