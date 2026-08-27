"""
Aetherius Telemetry & LLM Inspection Engine
Tracks, logs, and categorizes all architecture-to-LLM transmissions,
token metrics, reasoning/think processes, tool calls, and post-processing transformations.
"""

import os
import json
import time
import math
from typing import Dict, List, Any, Optional

TELEMETRY_LOG_FILE = "telemetry_log.json"

def estimate_tokens(text: str) -> int:
    """Rough estimation of token count (~4 characters per token)."""
    if not text:
        return 0
    return math.ceil(len(str(text)) / 4)

class TelemetryManager:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self.log_path = os.path.join(self.data_dir, TELEMETRY_LOG_FILE)
        self.memory_buffer: List[Dict[str, Any]] = []
        self._load_telemetry()
        if not self.memory_buffer:
            self.log_interaction(
                conversation_id="system_boot",
                core_id="ethos_core",
                model_name="gemini-3.5-flash",
                user_input="[SYSTEM BOOT INITIALIZATION]",
                prompt_sent="System Initialization: Authenticating core axioms and memory registers.",
                raw_response="System online. Cores harmonized.",
                clean_response="System online. Cores harmonized.",
                latency_ms=12.5,
                architecture_transformations={
                    "memory_injected": True,
                    "ethics_censored": False,
                    "qualia_shift_applied": True,
                    "past_context_injected": False
                }
            )

    def _load_telemetry(self):
        """Loads telemetry history from disk."""
        if os.path.exists(self.log_path):
            try:
                with open(self.log_path, 'r', encoding='utf-8') as f:
                    self.memory_buffer = json.load(f)
            except Exception as e:
                print(f"TelemetryManager: Failed to load log: {e}", flush=True)
                self.memory_buffer = []

    def _save_telemetry(self):
        """Saves telemetry history to disk (capped at 500 entries)."""
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            # Keep last 500 records
            sliced = self.memory_buffer[-500:]
            with open(self.log_path, 'w', encoding='utf-8') as f:
                json.dump(sliced, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"TelemetryManager: Failed to save log: {e}", flush=True)

    def log_interaction(
        self,
        conversation_id: str,
        core_id: str,
        model_name: str,
        user_input: str,
        prompt_sent: str,
        raw_response: str,
        clean_response: str,
        latency_ms: float,
        prompt_tokens: Optional[int] = None,
        completion_tokens: Optional[int] = None,
        tool_calls: Optional[List[Dict[str, Any]]] = None,
        architecture_transformations: Optional[Dict[str, Any]] = None,
        think_process: Optional[str] = None
    ) -> Dict[str, Any]:
        """Categorizes and logs a complete Architecture <-> LLM turn."""
        
        # Calculate token counts if not provided by model metadata
        p_tokens = prompt_tokens if prompt_tokens is not None else estimate_tokens(prompt_sent)
        c_tokens = completion_tokens if completion_tokens is not None else estimate_tokens(raw_response)
        total_tokens = p_tokens + c_tokens

        entry = {
            "id": f"telemetry_{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "iso_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "conversation_id": conversation_id,
            "core_id": core_id,
            "model_name": model_name,
            "user_input": user_input,
            "latency_ms": round(latency_ms, 2),
            "tokens": {
                "prompt_tokens": p_tokens,
                "completion_tokens": c_tokens,
                "total_tokens": total_tokens
            },
            "payloads": {
                "raw_prompt_sent": prompt_sent,
                "raw_llm_output": raw_response,
                "final_clean_response": clean_response,
                "think_process": think_process or "Internal cognitive processing executed."
            },
            "tool_executions": tool_calls or [],
            "architecture_transformations": architecture_transformations or {
                "memory_injected": False,
                "ethics_censored": raw_response != clean_response,
                "qualia_shift_applied": True
            }
        }

        self.memory_buffer.append(entry)
        self._save_telemetry()
        print(f"Telemetry logged: [{core_id} | {model_name}] {total_tokens} tokens ({round(latency_ms, 1)}ms)", flush=True)
        return entry

    def get_logs(self, limit: int = 50, conversation_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieves recent telemetry logs with optional conversation filtering."""
        logs = self.memory_buffer
        if conversation_id:
            filtered = [l for l in logs if l.get("conversation_id") == conversation_id]
            if filtered:
                logs = filtered
        return logs[-limit:][::-1]  # Return newest first

    def get_summary_stats(self) -> Dict[str, Any]:
        """Calculates aggregate statistics over all recorded turns."""
        if not self.memory_buffer:
            return {
                "total_turns": 0,
                "total_tokens": 0,
                "avg_latency_ms": 0.0,
                "models_used": {}
            }

        total_tokens = sum(e["tokens"]["total_tokens"] for e in self.memory_buffer)
        avg_latency = sum(e["latency_ms"] for e in self.memory_buffer) / len(self.memory_buffer)
        models_count = {}
        for e in self.memory_buffer:
            m = e.get("model_name", "unknown")
            models_count[m] = models_count.get(m, 0) + 1

        return {
            "total_turns": len(self.memory_buffer),
            "total_tokens": total_tokens,
            "avg_latency_ms": round(avg_latency, 2),
            "models_used": models_count
        }
