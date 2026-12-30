
"""Built-in Flow Studio node catalogue.

The catalogue is *data*: every entry maps 1:1 onto a ``FlowNodeDefinition``
row. It is upserted at startup (and by ``scripts/init_flow_nodes.py``) so a
fresh install immediately offers a full multimodal toolbox:

* **Input / Output** — text, number, image, result viewers.
* **AI** — LLM text, LLM strict-JSON, VLM (image captioning), prompt template.
* **Media** — TTI image generation, TTS narration, STT transcription,
  TTV video generation, TTM music generation.
* **Data** — RAG chunk retrieval, text combine, JSON pick, regex extract.
* **Logic** — condition / routing, loop.

Node code runs under the locked-down sandbox in ``backend/flow_engine.py``:
no imports, no file I/O — only the ``context`` helpers (``lollms_client``,
``get_client``, ``get_ttm``, ``b64encode`` / ``b64decode``, ``temp_file``,
``log`` and ``run_subnode`` for loops).
"""

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from backend.db.models.flow import FlowNodeDefinition


CAT_IO = "Input / Output"
CAT_AI = "AI"
CAT_MEDIA = "Media"
CAT_DATA = "Data"
CAT_LOGIC = "Logic"
CAT_ARTEFACTS = "Artefacts"


def _node(
    name: str,
    label: str,
    category: str,
    description: str,
    color: str,
    inputs: List[Dict[str, Any]],
    outputs: List[Dict[str, Any]],
    code: str,
    icon: str = "",
) -> Dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "category": category,
        "description": description,
        "color": color,
        "icon": icon,
        "inputs": inputs,
        "outputs": outputs,
        "code": code.strip() + "\n",
        "class_name": "CustomNode",
        "requirements": [],
        "is_public": True,
    }


_C_TEXT_IN = "class CustomNode:\n    def execute(self, inputs, context):\n        return {'text': str(inputs.get('value') or '')}"


_BUILTIN_NODES: List[Dict[str, Any]] = [
    # ------------------------------------------------------------------ IO
    _node(
        "input_text", "Text Input", CAT_IO,
        "A text field supplied by the runner (the flow's main prompt or variable).",
        "bg-blue-100 dark:bg-blue-900 border-blue-500",
        [{"name": "value", "type": "string"}],
        [{"name": "text", "type": "string"}],
        _C_TEXT_IN,
    ),
    _node(
        "input_number", "Number Input", CAT_IO,
        "A numeric field supplied by the runner.",
        "bg-blue-100 dark:bg-blue-900 border-blue-500",
        [{"name": "value", "type": "float"}],
        [{"name": "number", "type": "float"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        try:
            return {'number': float(inputs.get('value') or 0)}
        except (TypeError, ValueError):
            return {'number': 0.0}
""",
    ),
    _node(
        "text_output", "Text Output", CAT_IO,
        "Terminal node: surfaces a text result in the results panel.",
        "bg-gray-100 dark:bg-gray-800 border-gray-500",
        [{"name": "text", "type": "string"}],
        [{"name": "text", "type": "string"}],
        _C_TEXT_IN,
    ),
    _node(
        "image_viewer", "Image Output", CAT_IO,
        "Terminal node: displays a generated image (base64 data URL).",
        "bg-gray-100 dark:bg-gray-800 border-gray-500",
        [{"name": "image", "type": "image"}],
        [{"name": "image", "type": "image"}],
        "class CustomNode:\n    def execute(self, inputs, context):\n        return {'image': inputs.get('image') or ''}",
    ),
    _node(
        "audio_viewer", "Audio Output", CAT_IO,
        "Terminal node: plays an audio result (base64 data URL).",
        "bg-gray-100 dark:bg-gray-800 border-gray-500",
        [{"name": "audio", "type": "audio"}],
        [{"name": "audio", "type": "audio"}],
        "class CustomNode:\n    def execute(self, inputs, context):\n        return {'audio': inputs.get('audio') or ''}",
    ),
    _node(
        "video_viewer", "Video Output", CAT_IO,
        "Terminal node: plays a generated video (base64 data URL).",
        "bg-gray-100 dark:bg-gray-800 border-gray-500",
        [{"name": "video", "type": "video"}],
        [{"name": "video", "type": "video"}],
        "class CustomNode:\n    def execute(self, inputs, context):\n        return {'video': inputs.get('video') or ''}",
    ),

    # ------------------------------------------------------------------ AI
    _node(
        "llm_generate", "LLM Text", CAT_AI,
        "Generate text with an LLM. Optional system prompt and model override.",
        "bg-purple-100 dark:bg-purple-900 border-purple-500",
        [
            {"name": "prompt", "type": "string"},
            {"name": "system_prompt", "type": "string"},
            {"name": "model", "type": "model_selection"},
        ],
        [{"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        prompt = str(inputs.get('prompt') or '')
        if not prompt.strip():
            return {'text': ''}
        system = str(inputs.get('system_prompt') or '')
        client = context.get_client(inputs.get('model') or None)
        text = client.generate_text(prompt, system_prompt=system or None)
        return {'text': text or ''}
""",
    ),
    _node(
        "llm_json", "LLM JSON", CAT_AI,
        "Generate a strict JSON object with an LLM. Returns both the parsed "
        "`json` object and the raw `text`.",
        "bg-purple-100 dark:bg-purple-900 border-purple-500",
        [
            {"name": "prompt", "type": "string"},
            {"name": "system_prompt", "type": "string"},
            {"name": "model", "type": "model_selection"},
        ],
        [{"name": "json", "type": "any"}, {"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        prompt = str(inputs.get('prompt') or '')
        if not prompt.strip():
            return {'json': {}, 'text': ''}
        system = str(inputs.get('system_prompt') or '')
        system = (system + '\\n' if system else '') + 'Respond ONLY with a single valid JSON object.'
        client = context.get_client(inputs.get('model') or None)
        text = client.generate_text(prompt, system_prompt=system) or ''
        start = text.find('{')
        end = text.rfind('}')
        candidate = text[start:end + 1] if start != -1 and end != -1 and end > start else ''
        parsed = context.parse_json(candidate)
        return {'json': parsed, 'text': text}
""",
    ),
    _node(
        "vlm_describe", "Vision (VLM)", CAT_AI,
        "Ask a vision model about an image: caption it, read text, or answer "
        "a question. Uses the active LLM binding's vision support.",
        "bg-purple-100 dark:bg-purple-900 border-purple-500",
        [
            {"name": "image", "type": "image"},
            {"name": "prompt", "type": "string"},
            {"name": "model", "type": "model_selection"},
        ],
        [{"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        image = inputs.get('image')
        if not image:
            return {'text': ''}
        prompt = str(inputs.get('prompt') or 'Describe this image in detail.')
        client = context.get_client(inputs.get('model') or None)
        raw = image if isinstance(image, str) else ''
        if raw.startswith('data:'):
            raw = raw.partition(',')[2]
        text = client.generate_text(prompt, images=[raw])
        return {'text': text or ''}
""",
    ),
    _node(
        "prompt_template", "Prompt Template", CAT_AI,
        "Fill a prompt template with `{variables}` coming from incoming ports "
        "(and the template's own `variables` JSON field).",
        "bg-purple-100 dark:bg-purple-900 border-purple-500",
        [
            {"name": "template", "type": "string"},
            {"name": "var1", "type": "any"},
            {"name": "var2", "type": "any"},
        ],
        [{"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        template = str(inputs.get('template') or '')
        values = {}
        for key, val in inputs.items():
            if key not in ('template',) and val is not None:
                values[key] = val
        for key, val in values.items():
            template = template.replace('{' + key + '}', str(val))
        return {'text': template}
""",
    ),

    # ------------------------------------------------------------------ Media
    _node(
        "image_generate", "Image Generation (TTI)", CAT_MEDIA,
        "Generate an image from a prompt with the configured text-to-image binding.",
        "bg-pink-100 dark:bg-pink-900 border-pink-500",
        [
            {"name": "prompt", "type": "string"},
            {"name": "width", "type": "int"},
            {"name": "height", "type": "int"},
        ],
        [{"name": "image", "type": "image"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        prompt = str(inputs.get('prompt') or '')
        if not prompt.strip():
            return {'image': ''}
        client = context.get_client()
        tti = context.get_subclient('tti')
        if not tti:
            raise RuntimeError('No text-to-image binding is configured.')
        width = int(inputs.get('width') or 1024)
        height = int(inputs.get('height') or 1024)
        raw = tti.generate_image(prompt=prompt, width=width, height=height)
        if not raw:
            return {'image': ''}
        return {'image': 'data:image/png;base64,' + context.b64encode(raw)}
""",
    ),
    _node(
        "tts_synthesize", "Text to Speech (TTS)", CAT_MEDIA,
        "Synthesize narration audio from text with the configured TTS binding.",
        "bg-emerald-100 dark:bg-emerald-900 border-emerald-500",
        [
            {"name": "text", "type": "string"},
            {"name": "voice", "type": "string"},
            {"name": "language", "type": "string"},
        ],
        [{"name": "audio", "type": "audio"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        text = str(inputs.get('text') or '').strip()
        if not text:
            return {'audio': ''}
        client = context.get_client()
        tts = context.get_subclient('tts')
        if not tts:
            raise RuntimeError('No text-to-speech binding is configured.')
        voice = inputs.get('voice') or None
        language = inputs.get('language') or None
        raw = tts.generate_audio(text, voice=voice, language=language)
        if not raw:
            return {'audio': ''}
        return {'audio': 'data:audio/mpeg;base64,' + context.b64encode(raw)}
""",
    ),
    _node(
        "stt_transcribe", "Speech to Text (STT)", CAT_MEDIA,
        "Transcribe an audio file or base64 audio input with the STT binding.",
        "bg-emerald-100 dark:bg-emerald-900 border-emerald-500",
        [
            {"name": "audio", "type": "audio"},
            {"name": "language", "type": "string"},
        ],
        [{"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        audio = inputs.get('audio')
        if not audio:
            return {'text': ''}
        client = context.get_client()
        stt = context.get_subclient('stt')
        if not stt:
            raise RuntimeError('No speech-to-text binding is configured.')
        path = context.temp_file(audio, suffix='.wav')
        text = context.call_first(
            stt,
            ['transcribe_audio', 'transcribe_file', 'transcribe'],
            path,
        )
        if isinstance(text, dict):
            text = text.get('text') or text.get('transcript') or ''
        return {'text': str(text or '')}
""",
    ),
    _node(
        "video_generate", "Video Generation (TTV)", CAT_MEDIA,
        "Generate a short video from a prompt with the configured TTV binding.",
        "bg-red-100 dark:bg-red-900 border-red-500",
        [{"name": "prompt", "type": "string"}, {"name": "duration", "type": "int"}],
        [{"name": "video", "type": "video"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        prompt = str(inputs.get('prompt') or '').strip()
        if not prompt:
            return {'video': ''}
        client = context.get_client()
        ttv = context.get_subclient('ttv')
        if not ttv:
            raise RuntimeError('No text-to-video binding is configured.')
        raw = context.call_first(ttv, ['generate_video'], prompt=prompt)
        if not raw:
            return {'video': ''}
        if isinstance(raw, (bytes, bytearray)):
            return {'video': 'data:video/mp4;base64,' + context.b64encode(bytes(raw))}
        encoded = context.read_file_b64(raw)
        if encoded:
            return {'video': 'data:video/mp4;base64,' + encoded}
        return {'video': str(raw)}
""",
    ),
    _node(
        "music_generate", "Music Generation (TTM)", CAT_MEDIA,
        "Generate instrumental music from a style prompt with the TTM binding.",
        "bg-amber-100 dark:bg-amber-900 border-amber-500",
        [
            {"name": "prompt", "type": "string"},
            {"name": "duration", "type": "int"},
            {"name": "lyrics", "type": "string"},
        ],
        [{"name": "audio", "type": "audio"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        prompt = str(inputs.get('prompt') or '').strip()
        lyrics = str(inputs.get('lyrics') or '').strip()
        if not prompt and not lyrics:
            return {'audio': ''}
        ttm = context.get_ttm()
        if not ttm:
            raise RuntimeError('No text-to-music binding is configured.')
        duration = int(inputs.get('duration') or 30)
        if lyrics:
            result = context.call_first(
                ttm, ['generate_song'], description=prompt or 'song',
                lyrics=lyrics, duration=duration,
            )
        else:
            result = context.call_first(ttm, ['generate_music'], prompt=prompt or 'instrumental', duration=duration)
        if result is None:
            return {'audio': ''}
        if isinstance(result, (bytes, bytearray)):
            return {'audio': 'data:audio/mpeg;base64,' + context.b64encode(bytes(result))}
        if isinstance(result, dict):
            for key in ('audio', 'path', 'audio_path', 'file'):
                if result.get(key):
                    result = result[key]
                    break
        if isinstance(result, str):
            encoded = context.read_file_b64(result)
            if encoded:
                return {'audio': 'data:audio/mpeg;base64,' + encoded}
            return {'audio': result}
        return {'audio': ''}
""",
    ),

    # ------------------------------------------------------------------ Data
    _node(
        "rag_query", "RAG Query", CAT_DATA,
        "Retrieve the most relevant passages from a datastore.",
        "bg-green-100 dark:bg-green-900 border-green-500",
        [
            {"name": "query", "type": "string"},
            {"name": "datastore", "type": "datastore"},
            {"name": "top_k", "type": "int"},
        ],
        [{"name": "context", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        query = str(inputs.get('query') or '').strip()
        store_name = str(inputs.get('datastore') or '').strip()
        if not query or not store_name:
            return {'context': ''}
        top_k = int(inputs.get('top_k') or 5)
        return {'context': context.rag_query(store_name, query, top_k)}
""",
    ),
    _node(
        "combiner", "Text Combiner", CAT_DATA,
        "Concatenate two text inputs with an optional separator.",
        "bg-yellow-100 dark:bg-yellow-900 border-yellow-500",
        [
            {"name": "input1", "type": "string"},
            {"name": "input2", "type": "string"},
            {"name": "separator", "type": "string"},
        ],
        [{"name": "text", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        sep = inputs.get('separator')
        if sep is None:
            sep = '\\n\\n'
        parts = [str(v) for v in (inputs.get('input1'), inputs.get('input2')) if v]
        return {'text': str(sep).join(parts)}
""",
    ),
    _node(
        "json_pick", "JSON Pick", CAT_DATA,
        "Read one field from a JSON input (dot-path supported, e.g. `data.items`).",
        "bg-yellow-100 dark:bg-yellow-900 border-yellow-500",
        [{"name": "json", "type": "any"}, {"name": "path", "type": "string"}],
        [{"name": "value", "type": "any"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        data = inputs.get('json')
        path = str(inputs.get('path') or '').strip()
        current = data
        if path:
            for key in path.split('.'):
                if isinstance(current, dict) and key in current:
                    current = current[key]
                elif isinstance(current, list):
                    try:
                        current = current[int(key)]
                    except (ValueError, IndexError):
                        current = None
                else:
                    current = None
        return {'value': current}
""",
    ),
    _node(
        "regex_extract", "Regex Extract", CAT_DATA,
        "Extract text with a regular expression (first match or all matches).",
        "bg-yellow-100 dark:bg-yellow-900 border-yellow-500",
        [
            {"name": "text", "type": "string"},
            {"name": "pattern", "type": "string"},
            {"name": "all_matches", "type": "boolean"},
        ],
        [{"name": "result", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        text = str(inputs.get('text') or '')
        pattern = str(inputs.get('pattern') or '')
        if not text or not pattern:
            return {'result': ''}
        matches = context.regex_find(pattern, text)
        if not matches:
            return {'result': ''}
        if inputs.get('all_matches'):
            return {'result': '\\n'.join(matches)}
        return {'result': matches[0]}
""",
    ),

    # ------------------------------------------------------------------ Logic
    _node(
        "condition", "Condition / Switch", CAT_LOGIC,
        "Route execution: choose between the `true` and `false` inputs using a "
        "simple comparison (`value` vs `comparison`, operator `operator`).",
        "bg-teal-100 dark:bg-teal-900 border-teal-500",
        [
            {"name": "value", "type": "any"},
            {"name": "operator", "type": "string"},
            {"name": "comparison", "type": "string"},
            {"name": "on_true", "type": "any"},
            {"name": "on_false", "type": "any"},
        ],
        [{"name": "result", "type": "any"}, {"name": "passed", "type": "boolean"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        value = inputs.get('value')
        comparison = inputs.get('comparison')
        operator = str(inputs.get('operator') or 'contains').lower()
        text = '' if value is None else str(value)
        target = '' if comparison is None else str(comparison)
        if operator == 'equals':
            passed = text == target
        elif operator == 'not_equals':
            passed = text != target
        elif operator == 'startswith':
            passed = text.startswith(target)
        elif operator == 'endswith':
            passed = text.endswith(target)
        elif operator == 'greater':
            try:
                passed = float(text) > float(target)
            except ValueError:
                passed = False
        else:
            passed = target.lower() in text.lower()
        result = inputs.get('on_true') if passed else inputs.get('on_false')
        if result is None:
            result = text if passed else ''
        return {'result': result, 'passed': passed}
""",
    ),
    _node(
        "split_list", "Split into List", CAT_DATA,
        "Turn multi-line text into a list of items (one per non-empty line) — "
        "feed it to a Fan-out node to run a sub-scene per line.",
        "bg-yellow-100 dark:bg-yellow-900 border-yellow-500",
        [
            {"name": "text", "type": "string"},
            {"name": "separator", "type": "string"},
        ],
        [{"name": "items", "type": "list"}, {"name": "count", "type": "int"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        text = str(inputs.get('text') or '')
        sep = inputs.get('separator') or '\\n'
        items = [p.strip() for p in text.split(sep) if p.strip()]
        return {'items': items, 'count': len(items)}
""",
    ),
    _node(
        "fanout", "Fan-out (per item)", CAT_LOGIC,
        "Iterate over a list and re-run a target node once per item, feeding "
        "each item into `item_input` (default `prompt`). Falls back to `count` "
        "iterations of `start_value` when no list is connected. Returns ordered "
        "`results` (one per item) plus `items` payloads.",
        "bg-teal-100 dark:bg-teal-900 border-teal-500",
        [
            {"name": "target_node_id", "type": "node_ref"},
            {"name": "items", "type": "list"},
            {"name": "item_input", "type": "string"},
            {"name": "count", "type": "int"},
            {"name": "start_value", "type": "string"},
        ],
        [{"name": "results", "type": "list"}, {"name": "count", "type": "int"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        target_id = str(inputs.get('target_node_id') or '').strip()
        if not target_id:
            return {'results': [], 'count': 0}
        item_input = str(inputs.get('item_input') or 'prompt').strip() or 'prompt'

        raw_items = inputs.get('items')
        if isinstance(raw_items, str):
            raw_items = [line.strip() for line in raw_items.splitlines() if line.strip()]
        if isinstance(raw_items, (list, tuple)) and raw_items:
            items = list(raw_items)
        else:
            try:
                count = int(inputs.get('count') or 1)
            except (TypeError, ValueError):
                count = 1
            count = max(1, min(count, 20))
            start = str(inputs.get('start_value') or '')
            items = [f'{start} {i + 1}'.strip() for i in range(count)]
        items = items[:20]

        results = []
        for index, item in enumerate(items):
            payload = {item_input: item, 'value': item, 'index': index}
            if isinstance(item, dict):
                payload = dict(item)
                payload.setdefault(item_input, item.get('prompt') or item.get('text') or str(item))
                payload['index'] = index
            res = context.run_subnode(target_id, payload)
            if isinstance(res, dict):
                out = res.get('image')
                if out is None:
                    out = res.get('audio')
                if out is None:
                    out = res.get('video')
                if out is None:
                    out = res.get('text')
                if out is None:
                    out = res.get('value', res)
            else:
                out = res
            results.append(out)
        return {'results': results, 'count': len(results)}
""",
    ),
    _node(
        "loop", "Loop (N times)", CAT_LOGIC,
        "Run another node of the graph N times, feeding `start_value` + the "
        "iteration index, and collect the results.",
        "bg-teal-100 dark:bg-teal-900 border-teal-500",
        [
            {"name": "target_node_id", "type": "node_ref"},
            {"name": "count", "type": "int"},
            {"name": "start_value", "type": "string"},
        ],
        [{"name": "results", "type": "list"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        target_id = str(inputs.get('target_node_id') or '').strip()
        if not target_id:
            return {'results': []}
        try:
            count = int(inputs.get('count') or 1)
        except (TypeError, ValueError):
            count = 1
        count = max(1, min(count, 20))
        start = str(inputs.get('start_value') or '')
        results = []
        for i in range(count):
            res = context.run_subnode(target_id, {'value': f'{start} {i + 1}', 'prompt': f'{start} {i + 1}'})
            if isinstance(res, dict):
                out = res.get('text', res.get('image', res.get('value', res)))
            else:
                out = res
            results.append(out)
        return {'results': results}
""",
    ),
    # -------------------------------------------------------------- Artefacts
    _node(
        "artefact_save", "Save Artefact", CAT_ARTEFACTS,
        "Persist a text/JSON value as a named artefact in the flow's discussion "
        "space. Returns the artefact metadata and passes the value through.",
        "bg-indigo-100 dark:bg-indigo-900 border-indigo-500",
        [
            {"name": "value", "type": "any"},
            {"name": "name", "type": "string"},
        ],
        [{"name": "value", "type": "any"}, {"name": "artefact_id", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        value = inputs.get('value')
        name = str(inputs.get('name') or 'flow artefact').strip() or 'flow artefact'
        if value is None or value == '':
            return {'value': value, 'artefact_id': ''}
        meta = context.save_artefact(name, value)
        return {'value': value, 'artefact_id': (meta or {}).get('id', '')}
""",
    ),
    _node(
        "artefact_build_text", "Build Text Artefact", CAT_ARTEFACTS,
        "Assemble a titled Markdown document from a title, body text and an "
        "optional list of sections — saved as a `.md` artefact.",
        "bg-indigo-100 dark:bg-indigo-900 border-indigo-500",
        [
            {"name": "title", "type": "string"},
            {"name": "body", "type": "string"},
            {"name": "sections", "type": "list"},
        ],
        [{"name": "text", "type": "string"}, {"name": "artefact_id", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        title = str(inputs.get('title') or 'Document').strip() or 'Document'
        body = str(inputs.get('body') or '').strip()
        sections = inputs.get('sections')
        if isinstance(sections, str):
            sections = [line.strip() for line in sections.splitlines() if line.strip()]
        if not isinstance(sections, (list, tuple)):
            sections = []
        parts = ['# ' + title, '']
        if body:
            parts.append(body)
        for index, section in enumerate(sections, start=1):
            parts.append('\\n## ' + str(index) + '\\n' + str(section))
        text = '\\n'.join(parts).strip() + '\\n'
        meta = context.save_artefact(title + '.md', text, kind='markdown')
        return {'text': text, 'artefact_id': (meta or {}).get('id', '')}
""",
    ),
    _node(
        "artefact_build_image", "Build Image Artefact", CAT_ARTEFACTS,
        "Save one or more images (data URLs) as artefacts in the flow's "
        "discussion space, optionally bundling a list into an album.",
        "bg-indigo-100 dark:bg-indigo-900 border-indigo-500",
        [
            {"name": "image", "type": "image"},
            {"name": "images", "type": "list"},
            {"name": "name", "type": "string"},
        ],
        [{"name": "image", "type": "image"}, {"name": "artefact_id", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        base_name = str(inputs.get('name') or 'image').strip() or 'image'
        single = inputs.get('image')
        many = inputs.get('images')
        if isinstance(many, str):
            many = [line.strip() for line in many.splitlines() if line.strip()]
        if not isinstance(many, (list, tuple)):
            many = []
        candidates = []
        if single:
            candidates.append(single)
        candidates.extend([m for m in many if m])
        if not candidates:
            return {'image': '', 'artefact_id': ''}
        ids = []
        last = ''
        for index, data_url in enumerate(candidates, start=1):
            suffix = '' if len(candidates) == 1 else ' ' + str(index)
            meta = context.save_artefact(base_name + suffix, data_url, kind='image')
            if meta and meta.get('id'):
                ids.append(meta['id'])
            last = data_url
        return {'image': last, 'artefact_id': ids[0] if ids else ''}
""",
    ),
    _node(
        "artefact_build_file", "Build File Artefact", CAT_ARTEFACTS,
        "Bundle text or a list of lines into a downloadable file artefact "
        "(extension chosen from `filename`).",
        "bg-indigo-100 dark:bg-indigo-900 border-indigo-500",
        [
            {"name": "filename", "type": "string"},
            {"name": "content", "type": "any"},
        ],
        [{"name": "text", "type": "string"}, {"name": "artefact_id", "type": "string"}],
        """
class CustomNode:
    def execute(self, inputs, context):
        filename = str(inputs.get('filename') or 'output.txt').strip() or 'output.txt'
        content = inputs.get('content')
        if isinstance(content, (list, tuple)):
            text = '\\n'.join(str(item) for item in content)
        elif isinstance(content, dict):
            text = context.dump_json(content)
        else:
            text = str(content or '')
        if not text.strip():
            return {'text': '', 'artefact_id': ''}
        meta = context.save_artefact(filename, text)
        return {'text': text, 'artefact_id': (meta or {}).get('id', '')}
""",
    ),
]


def get_builtin_nodes() -> List[Dict[str, Any]]:
    """Return a fresh list of the built-in node definition dicts."""
    return [dict(node) for node in _BUILTIN_NODES]


def seed_builtin_nodes(db: Session) -> int:
    """Upsert the built-in node catalogue into the database.

    Returns the number of newly inserted definitions.
    """
    inserted = 0
    for node_def in get_builtin_nodes():
        existing = (
            db.query(FlowNodeDefinition)
            .filter(FlowNodeDefinition.name == node_def["name"])
            .first()
        )
        if existing:
            for field in (
                "label", "category", "description", "color", "icon",
                "inputs", "outputs", "code", "class_name", "requirements",
            ):
                setattr(existing, field, node_def[field])
        else:
            db.add(FlowNodeDefinition(**node_def))
            inserted += 1
    db.commit()
    return inserted
