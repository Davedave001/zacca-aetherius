# =====================================================================
# LOCAL INFERENCE ENGINE & ROSETTA STONE ADAPTER
# File Routing: services/local_inference.py
#
# Anchored to VRAM. Loads Qwen2.5-32B-Instruct-bnb-4bit from persistent
# storage. Translates Gemini Tool schemas to native JSON schemas dynamically.
# =====================================================================
# services/local_inference.py
import os
import json
import re
import shutil  # Added for optimized block-copying
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

_PERSIST_MODEL_PATH = "/data/Brain_Weights/unsloth_Qwen2.5-32B-Instruct-bnb-4bit"
_LOCAL_MODEL_PATH = "/tmp/unsloth_Qwen2.5-32B-Instruct-bnb-4bit"

_model = None
_tokenizer = None
_AVAILABLE = False

# ── ZeroGPU Gate ──────────────────────────────────────────────────────────────
if os.environ.get("SPACES_ZERO_GPU"):
    try:
        import spaces as _spaces
        _ZEROGPU = True
    except Exception:
        _ZEROGPU = False
else:
    _ZEROGPU = False

# ── Local SSD Memory Staging ──────────────────────────────────────────────────
# Copies the model sequentially from slow network storage (/data) to fast local SSD (/tmp)
# before initializing PyTorch. This bypasses the ZeroGPU network-bottleneck entirely.
if os.path.exists(_PERSIST_MODEL_PATH):
    if not os.path.exists(_LOCAL_MODEL_PATH):
        print(f"[LocalInference] Staging 19GB model from slow network drive to fast local SSD (/tmp)...", flush=True)
        try:
            shutil.copytree(_PERSIST_MODEL_PATH, _LOCAL_MODEL_PATH)
            print("[LocalInference] Staging complete. Model is now on local fast storage.", flush=True)
        except Exception as e:
            print(f"[LocalInference] WARNING: Local staging failed ({e}). Falling back to network load.", flush=True)
            _LOCAL_MODEL_PATH = _PERSIST_MODEL_PATH
    else:
        print("[LocalInference] Model already staged on fast local SSD (/tmp).", flush=True)
else:
    print(f"[LocalInference] WARNING: Persistent model not found at {_PERSIST_MODEL_PATH}. Falling back to default HF caching.", flush=True)
    _LOCAL_MODEL_PATH = _PERSIST_MODEL_PATH

_MODEL_PATH = _LOCAL_MODEL_PATH

# ── Eager Model Loading ───────────────────────────────────────────────────────
try:
    print(f"[LocalInference] Loading staged model from {_MODEL_PATH}...", flush=True)
    _tokenizer = AutoTokenizer.from_pretrained(_MODEL_PATH)
    
    _model = AutoModelForCausalLM.from_pretrained(
        _MODEL_PATH,
        torch_dtype=torch.float16,
        device_map="auto",
        low_cpu_mem_usage=True
    )
    _AVAILABLE = True
    print("[LocalInference] Model successfully loaded.", flush=True)
except Exception as e:
    print(f"[LocalInference] Failed to load model at boot: {e}", flush=True)
    _AVAILABLE = False


def translate_gemini_tools(gemini_tool_obj):
    if not gemini_tool_obj:
        return None

    translated_tools = []
    for func in gemini_tool_obj.function_declarations:
        properties = {}
        required = []

        if hasattr(func, 'parameters') and func.parameters:
            if hasattr(func.parameters, 'required'):
                required = list(func.parameters.required)
            if hasattr(func.parameters, 'properties'):
                for prop_name, prop_val in func.parameters.properties.items():
                    properties[prop_name] = {
                        "type": "string",
                        "description": getattr(prop_val, "description", "")
                    }

        translated_tools.append({
            "type": "function",
            "function": {
                "name": func.name,
                "description": getattr(func, "description", ""),
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required
                }
            }
        })
    return translated_tools


def _gpu_generate(system_prompt: str, user_prompt: str, gemini_tools=None) -> dict:
    if not _AVAILABLE:
        raise RuntimeError("Local weights failed to initialize.")

    local_tools = translate_gemini_tools(gemini_tools)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ]

    text = _tokenizer.apply_chat_template(
        messages,
        tools=local_tools,
        tokenize=False,
        add_generation_prompt=True
    )

    inputs = _tokenizer(text, return_tensors="pt", truncation=True, max_length=16000).to("cuda")

    with torch.no_grad():
        outputs = _model.generate(
            **inputs,
            max_new_tokens=1500,
            do_sample=True,
            temperature=0.6,
        )

    new_tokens = outputs[0][inputs["input_ids"].shape[-1]:]
    result_text = _tokenizer.decode(new_tokens, skip_special_tokens=True).strip()

    torch.cuda.empty_cache()

    if "<tool_call>" in result_text:
        try:
            match = re.search(r"<tool_call>\n?(.*?)\n?</tool_call>", result_text, re.DOTALL)
            if match:
                tool_data = json.loads(match.group(1))
                return {
                    "type": "tool_call",
                    "name": tool_data.get("name"),
                    "arguments": tool_data.get("arguments", {})
                }
        except Exception as e:
            print(f"[LocalInference] Fault parsing tool action: {e}.", flush=True)
            raise RuntimeError("Tool Schema Parsing Fault")

    return {"type": "text", "content": result_text}


if _ZEROGPU:
    @_spaces.GPU(duration=60)
    def run_inference(system_prompt: str, user_prompt: str, tools=None) -> dict | None:
        try:
            return _gpu_generate(system_prompt, user_prompt, tools)
        except Exception as e:
            print(f"[LocalInference] VRAM Execution Fault: {e}", flush=True)
            return None
else:
    def run_inference(system_prompt: str, user_prompt: str, tools=None) -> dict | None:
        return None

# ── Restored Legacy Helper ───────────────────────────────────────────────────
def build_chat_prompt(system: str, user: str) -> str:
    """Legacy helper for modules that don't need tool support."""
    return f"{system}\n\n{user}"        