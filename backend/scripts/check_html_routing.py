from app.models.chat import ChatRequest
from app.routing import dispatcher as d
from app.routing.dispatcher import _policy_route_turn

message = 'Bantu saya bikin flyer mengajak masyarakat untuk memilah sampah.'
print('VSCODE_CREATION_RE', bool(d.VSCODE_CREATION_RE.search(message)))
print('PRESENTATION_CREATION_RE', bool(d.PRESENTATION_CREATION_RE.search(message)))
result, trace = _policy_route_turn(ChatRequest(message=message, sessionId='test'), 'test')
print('trace', trace)
print('agent', result.get('agent'))
print('aiSource', result.get('aiSource'))
print('resultText', result.get('resultText')[:400])
