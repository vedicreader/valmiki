"Server text-to-speech and speech-to-text, through OpenAI or ElevenLabs when a key is set; the page falls back to the browser's own."
import json, os, urllib.request, uuid

__all__ = ['tts_provider', 'stt_provider', 'speak', 'transcribe', 'VOICES']

#: OpenAI voices, for the bot form
VOICES = ('alloy', 'ash', 'ballad', 'coral', 'echo', 'fable', 'nova', 'onyx', 'sage', 'shimmer', 'verse')
OPENAI = 'https://api.openai.com/v1'

def tts_provider():
    "`$VALMIKI_TTS` if set ('openai', 'elevenlabs' or 'browser'), else the first provider with a key, else ''."
    p = os.environ.get('VALMIKI_TTS', '').lower()
    if p: return '' if p == 'browser' else p
    return 'openai' if os.environ.get('OPENAI_API_KEY') else 'elevenlabs' if os.environ.get('ELEVENLABS_API_KEY') else ''

def stt_provider(): return 'openai' if os.environ.get('OPENAI_API_KEY') and os.environ.get('VALMIKI_STT', 'openai') != 'browser' else ''

def _post(url, body, hdrs, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=hdrs), timeout=timeout) as r: return r.read()

def speak(text, voice=''):
    "`(audio bytes, mime)` for `text` in `voice`, from the configured provider."
    p = tts_provider()
    if p == 'openai':
        body = json.dumps({'model': os.environ.get('VALMIKI_TTS_MODEL', 'gpt-4o-mini-tts'), 'voice': voice if voice in VOICES else 'alloy', 'input': text[:4000], 'response_format': 'mp3'}).encode()
        return _post(f'{OPENAI}/audio/speech', body, {'Authorization': f"Bearer {os.environ['OPENAI_API_KEY']}", 'Content-Type': 'application/json'}), 'audio/mpeg'
    if p == 'elevenlabs':
        vid = voice if voice and voice not in VOICES else os.environ.get('ELEVENLABS_VOICE', 'JBFqnCBsd6RMkjVDRZzb')
        body = json.dumps({'text': text[:4000], 'model_id': os.environ.get('VALMIKI_TTS_MODEL', 'eleven_flash_v2_5')}).encode()
        return _post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}', body, {'xi-api-key': os.environ['ELEVENLABS_API_KEY'], 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'}), 'audio/mpeg'
    raise RuntimeError('no server voice: set OPENAI_API_KEY or ELEVENLABS_API_KEY')

def audio_form(field, audio, mime, **fields):
    "Multipart body and content type for one recording and its text fields."
    b = uuid.uuid4().hex
    ext = 'mp3' if mime == 'audio/mpeg' else mime.split('/')[-1].split(';')[0] or 'webm'
    def part(name, val, extra=''):
        return f'--{b}\r\nContent-Disposition: form-data; name="{name}"{extra}\r\n\r\n'.encode() + val + b'\r\n'
    body = b''.join(part(k, v.encode()) for k, v in fields.items())
    body += part(field, audio, f'; filename="speech.{ext}"\r\nContent-Type: {mime}') + f'--{b}--\r\n'.encode()
    return body, f'multipart/form-data; boundary={b}'

def transcribe(audio, mime='audio/webm'):
    "The text of a recording, through OpenAI's transcription model."
    if not stt_provider(): raise RuntimeError('no server transcription: set OPENAI_API_KEY')
    body, content = audio_form('file', audio, mime, model=os.environ.get('VALMIKI_STT_MODEL', 'gpt-4o-mini-transcribe'))
    out = _post(f'{OPENAI}/audio/transcriptions', body, {'Authorization': f"Bearer {os.environ['OPENAI_API_KEY']}", 'Content-Type': content})
    return json.loads(out).get('text', '')
