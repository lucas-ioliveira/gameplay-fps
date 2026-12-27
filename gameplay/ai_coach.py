"""
Motor de IA Pluggável do Gunfight Lab (Gemini API via Google AI Studio ou Ollama local).
Usa apenas `requests` (zero SDK pesado extra) e suporta análise multimodal (texto + imagens).
"""
import base64
import io
import json
import re
import time
from typing import Any

import requests
from django.conf import settings
from django.utils import timezone
from PIL import Image


VALID_RESULTS = {'derrota', 'vitoria', 'troca'}
VALID_DISTANCES = {'curta', 'media', 'longa'}
VALID_CAUSES = {
    'posicionamento',
    'decisao',
    'rotational_aa',
    'centering',
    'camera_break',
    'ads_hipfire',
    'sens_deadzone',
    'vitoria_limpa',
    'nao_classificado',
}


def get_active_provider() -> str:
    provider = getattr(settings, 'AI_PROVIDER', 'ollama')
    if provider == 'gemini' and not getattr(settings, 'GEMINI_API_KEY', ''):
        return 'ollama'
    return provider


def _read_field_as_b64(file_field, max_width: int = 1024) -> tuple[str, str]:
    """Lê a imagem e redimensiona para max_width em JPEG leve (acelera 5-10x modelos de visão em CPU)."""
    with file_field.open('rb') as fp:
        raw = fp.read()
    try:
        img = Image.open(io.BytesIO(raw))
        if img.mode not in ('RGB', 'L'):
            img = img.convert('RGB')
        w, h = img.size
        if w > max_width:
            new_h = max(1, int(h * (max_width / w)))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=82, optimize=True)
        return base64.b64encode(buf.getvalue()).decode('ascii'), 'image/jpeg'
    except Exception:
        name = (file_field.name or '').lower()
        mime = 'image/png' if name.endswith('.png') else 'image/jpeg'
        return base64.b64encode(raw).decode('ascii'), mime


GEMINI_FALLBACK_MODELS = [
    'gemini-3.5-flash-lite',
    'gemini-3.5-flash',
    'gemini-3.1-flash-lite',
    'gemini-flash-lite-latest',
]


def _call_gemini(prompt: str, images: list[tuple[str, str]], expect_json: bool = False) -> str:
    api_key = getattr(settings, 'GEMINI_API_KEY', '')
    primary_model = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')
    if not api_key:
        raise RuntimeError('GEMINI_API_KEY não configurada no envs/.env.')

    parts: list[dict[str, Any]] = [{'text': prompt}]
    for b64, mime in images:
        parts.append({'inline_data': {'mime_type': mime, 'data': b64}})

    payload: dict[str, Any] = {'contents': [{'parts': parts}]}
    if expect_json:
        payload['generationConfig'] = {'responseMimeType': 'application/json'}

    candidates = [primary_model] + [m for m in GEMINI_FALLBACK_MODELS if m != primary_model]
    last_err = ''

    for model in candidates:
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}'
        for attempt in range(2):
            resp = requests.post(url, json=payload, timeout=120)
            if resp.status_code < 400:
                data = resp.json()
                try:
                    return data['candidates'][0]['content']['parts'][0]['text']
                except (KeyError, IndexError) as exc:
                    raise RuntimeError(f'Resposta inesperada da Gemini API: {str(data)[:300]}') from exc

            last_err = f'Gemini API ({model}) HTTP {resp.status_code}: {resp.text[:250]}'
            if resp.status_code in (503, 429) and attempt == 0:
                time.sleep(2)
                continue
            if resp.status_code in (503, 429, 404):
                break  # tenta o próximo modelo da cadeia de fallback
            raise RuntimeError(last_err)

    raise RuntimeError(last_err or 'Nenhum modelo Gemini respondeu no momento.')


def _call_ollama(prompt: str, images: list[tuple[str, str]], expect_json: bool = False) -> str:
    base_url = getattr(settings, 'OLLAMA_BASE_URL', 'http://172.21.0.1:11434')
    model = getattr(settings, 'OLLAMA_MODEL', 'qwen3.5:9b')

    msg: dict[str, Any] = {'role': 'user', 'content': prompt}
    if images:
        msg['images'] = [b64 for b64, _ in images]

    payload: dict[str, Any] = {
        'model': model,
        'messages': [msg],
        'stream': False,
        'options': {
            'num_predict': 450,
            'temperature': 0.2,
        },
    }
    if expect_json:
        payload['format'] = 'json'

    url = f'{base_url}/api/chat'
    try:
        resp = requests.post(url, json=payload, timeout=240)
    except requests.RequestException as exc:
        raise RuntimeError(f'Não foi possível conectar ao Ollama em {base_url}: {exc}') from exc

    if resp.status_code >= 400:
        raise RuntimeError(f'Ollama HTTP {resp.status_code}: {resp.text[:300]}')

    data = resp.json()
    return (data.get('message') or {}).get('content', '').strip()


def call_ai(prompt: str, images: list[tuple[str, str]] | None = None, expect_json: bool = False) -> str:
    imgs = images or []
    provider = get_active_provider()
    if provider == 'gemini':
        return _call_gemini(prompt, imgs, expect_json=expect_json)
    return _call_ollama(prompt, imgs, expect_json=expect_json)


def _extract_json_object(raw_text: str) -> dict:
    text = raw_text.strip()
    fence = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        brace = re.search(r'(\{.*\})', text, re.DOTALL)
        if brace:
            text = brace.group(1)
    return json.loads(text)


def analyze_clip_with_ai(clip) -> dict:
    """Analisa o storyboard de 8 frames de um GunfightClip e atualiza seus campos."""
    if not clip.storyboard_image:
        raise RuntimeError('Este clipe ainda não possui storyboard. Envie o vídeo MP4 primeiro.')

    max_w = 1920 if get_active_provider() == 'gemini' else 1024
    img_b64 = _read_field_as_b64(clip.storyboard_image, max_width=max_w)
    prompt = f"""Você é um coach profissional de FPS ({clip.game.name}, controle/console).
Analise esta imagem storyboard de 8 frames (grade 4x2 em ordem cronológica: cima esquerda->direita = frames 1..4; baixo esquerda->direita = frames 5..8).

Responda EXCLUSIVAMENTE com um JSON válido contendo:
{{
  "result": "derrota" | "vitoria" | "troca",
  "distance": "curta" | "media" | "longa",
  "root_cause": "posicionamento" | "decisao" | "rotational_aa" | "centering" | "camera_break" | "ads_hipfire" | "sens_deadzone" | "vitoria_limpa",
  "weapon": "nome ou tipo da arma visível no HUD",
  "highlight": true ou false,
  "notes": "1 a 2 frases objetivas em PT-BR explicando o que aconteceu e, se for derrota, a correção prática principal."
}}"""

    raw = call_ai(prompt, images=[img_b64], expect_json=True)
    parsed = _extract_json_object(raw)

    result = parsed.get('result', clip.result)
    distance = parsed.get('distance', clip.distance)
    root_cause = parsed.get('root_cause', clip.root_cause)
    weapon = str(parsed.get('weapon', '') or '').strip()[:80]
    highlight = bool(parsed.get('highlight', False))
    notes = str(parsed.get('notes', '') or '').strip()

    clip.result = result if result in VALID_RESULTS else clip.result
    clip.distance = distance if distance in VALID_DISTANCES else clip.distance
    clip.root_cause = root_cause if root_cause in VALID_CAUSES else 'nao_classificado'
    if weapon:
        clip.weapon = weapon
    clip.highlight = highlight
    if notes:
        clip.notes = f'[HIGHLIGHT] {notes}' if highlight and not notes.startswith('[HIGHLIGHT]') else notes
    clip.status = 'revisado'
    clip.save()
    return parsed


def audit_setup_with_ai(setup) -> str:
    """Audita um SetupProfile (campos de texto + até 6 prints anexados) e salva o diagnóstico."""
    max_w = 1920 if get_active_provider() == 'gemini' else 1024
    images: list[tuple[str, str]] = []
    for shot in setup.screenshots.filter(active=True)[:6]:
        if shot.image:
            images.append(_read_field_as_b64(shot.image, max_width=max_w))

    prompt = f"""Você é um coach especialista em FPS competitivo no controle ({setup.game.name}).
Faça uma auditoria técnica clara, objetiva e em português (PT-BR) deste setup de jogador, com foco em desempenho em curta distância (CQB), nitidez visual e consistência de mira.

Regras técnicas OBRIGATÓRIAS (não erre estes fundamentos de controle):
- Deixar a zona morta em 0% no app do controle (ex: GameSir Nexus) e controlar a zona morta apenas dentro do jogo (2 a 5) é a PRÁTICA CORRETA e NÃO é conflito de software. Só alerte sobre "dupla zona morta" se AMBOS (app e jogo) estiverem acima de 0. Nunca recomende zerar ambos (0 no app + 0 no jogo), pois a folga mecânica natural da mola gera stick drift.
- No Warzone/BF6 no controle, multiplicador de ADS zoom baixo entre 0.75 e 0.90 com curva Dinâmica é padrão competitivo de pro players — não recomende subir para 1.00 sem evidência de undershoot.
- Movimento de câmera em 50%, profundidade de campo OFF, motion blur OFF e granulação 0.00 já são o padrão competitivo ideal.
- Seja honesto: se o setup já estiver excelente, diga claramente que não precisa mexer na sensibilidade/deadzone e dê dicas práticas de treino.

Dados informados pelo jogador:
- Jogo: {setup.game.name}
- Título: {setup.title}
- Plataforma: {setup.platform}
- Monitor / Hz: {setup.monitor}
- Controle: {setup.controller}
- FOV: {setup.fov}
- Sensibilidade: {setup.sensitivity}
- Multiplicador ADS: {setup.ads_multiplier}
- Curva de Resposta: {setup.response_curve}
- Deadzones: {setup.deadzones}
- Observações do jogador: {setup.notes}
- Prints anexados: {len(images)} imagem(ns) das configurações.

Estruture sua resposta em 3 blocos curtos usando Markdown simples (###, **negrito**, listas):
### 1. O que já está excelente (não mexer)
### 2. Pontos de atenção / ajustes recomendados
### 3. Veredito prático para CQB (curta distância)"""

    diagnosis = call_ai(prompt, images=images, expect_json=False).strip()
    setup.ai_audit = diagnosis
    setup.ai_audited_at = timezone.now()
    setup.save(update_fields=['ai_audit', 'ai_audited_at', 'updated_at'])
    return diagnosis
