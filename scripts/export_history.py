#!/usr/bin/env python3
"""
Export complete unedited conversation history from Antigravity session transcript
to ai_logs/antigravity_history.md as well as preserving transcript.jsonl.
"""

import json
import os
import shutil

INPUT_FULL_LOG = "/Users/deepakarora/.gemini/antigravity/brain/b80521f5-4b33-4687-970a-b130c2ca15af/.system_generated/logs/transcript_full.jsonl"
INPUT_JSONL = "/Users/deepakarora/.gemini/antigravity/brain/b80521f5-4b33-4687-970a-b130c2ca15af/.system_generated/logs/transcript.jsonl"

AI_LOGS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ai_logs")
OUTPUT_MD = os.path.join(AI_LOGS_DIR, "antigravity_history.md")
OUTPUT_JSONL = os.path.join(AI_LOGS_DIR, "transcript.jsonl")


def export_history():
    os.makedirs(AI_LOGS_DIR, exist_ok=True)

    # 1. Also copy original transcript.jsonl to ai_logs
    if os.path.exists(INPUT_JSONL):
        shutil.copy(INPUT_JSONL, OUTPUT_JSONL)
        print(f"Copied raw transcript to: {OUTPUT_JSONL}")

    # 2. Parse transcript_full.jsonl and build markdown
    with open(INPUT_FULL_LOG, "r", encoding="utf-8") as f:
        steps = [json.loads(line) for line in f]

    print(f"Loaded {len(steps)} steps from full transcript.")

    with open(OUTPUT_MD, "w", encoding="utf-8") as out:
        out.write("# Antigravity Interaction History & Complete Development Log\n\n")
        out.write(
            "This log captures the unedited chronological history of all interactions, prompts, "
            "design decisions, code implementations, error traces, and debugging cycles during "
            "the development of the Ridgeline Weather Network Quality Control System.\n\n"
        )
        out.write("---\n\n")

        for step in steps:
            idx = step.get("step_index", "")
            src = step.get("source", "")
            stype = step.get("type", "")
            created = step.get("created_at", "")
            status = step.get("status", "")

            if src == "USER_EXPLICIT" or stype == "USER_INPUT":
                out.write(f"## 👤 [Step {idx}] User Request / Prompt\n\n")
                out.write(f"**Timestamp:** `{created}`\n\n")
                content = step.get("content", "")
                out.write(content.strip() + "\n\n")
                out.write("---\n\n")

            elif src == "MODEL" and stype == "PLANNER_RESPONSE":
                out.write(f"## 🤖 [Step {idx}] Antigravity (Model)\n\n")
                out.write(f"**Timestamp:** `{created}` | **Status:** `{status}`\n\n")

                thinking = step.get("thinking", "")
                if thinking:
                    out.write("<details>\n<summary><b>Model Thinking & Reasoning Process</b></summary>\n\n")
                    out.write(thinking.strip() + "\n\n")
                    out.write("</details>\n\n")

                content = step.get("content", "")
                if content:
                    out.write("### Response\n\n")
                    out.write(content.strip() + "\n\n")

                tool_calls = step.get("tool_calls", [])
                if tool_calls:
                    out.write("### Tool Invocations\n\n")
                    for tc in tool_calls:
                        name = tc.get("name", "tool")
                        args = tc.get("args", {})
                        summary = args.get("toolSummary", "") or args.get("toolAction", "")
                        out.write(f"* **`{name}`** ({summary})\n")
                        if "CommandLine" in args:
                            out.write(f"  * Command: `{args['CommandLine']}`\n")
                        if "TargetFile" in args:
                            out.write(f"  * Target File: `{args['TargetFile']}`\n")
                        if "AbsolutePath" in args:
                            out.write(f"  * Absolute Path: `{args['AbsolutePath']}`\n")
                        if "DirectoryPath" in args:
                            out.write(f"  * Directory Path: `{args['DirectoryPath']}`\n")
                        if "Query" in args:
                            out.write(f"  * Query: `{args['Query']}`\n")
                    out.write("\n")

                out.write("---\n\n")

            elif stype == "GENERIC":
                out.write(f"### ⚙️ [Step {idx}] Environment / Tool Output\n\n")
                out.write(f"**Timestamp:** `{created}` | **Source:** `{src}`\n\n")
                content = step.get("content", "")
                if content:
                    out.write("```text\n")
                    out.write(content.strip() + "\n")
                    out.write("```\n\n")
                out.write("---\n\n")

            elif stype == "ERROR_MESSAGE":
                out.write(f"### ⚠️ [Step {idx}] Error Message\n\n")
                out.write(f"**Timestamp:** `{created}`\n\n")
                content = step.get("content", "")
                if content:
                    out.write("```text\n")
                    out.write(content.strip() + "\n")
                    out.write("```\n\n")
                out.write("---\n\n")

            elif stype == "SYSTEM_MESSAGE":
                out.write(f"### ℹ️ [Step {idx}] System Notification\n\n")
                out.write(f"**Timestamp:** `{created}`\n\n")
                content = step.get("content", "")
                if content:
                    out.write("```text\n")
                    out.write(content.strip() + "\n")
                    out.write("```\n\n")
                out.write("---\n\n")

            elif stype == "CHECKPOINT":
                out.write(f"### 📌 [Step {idx}] Context Checkpoint\n\n")
                out.write(f"**Timestamp:** `{created}`\n\n")
                content = step.get("content", "")
                if content:
                    out.write(content.strip() + "\n\n")
                out.write("---\n\n")

    print(f"Wrote complete markdown transcript to: {OUTPUT_MD}")
    file_size_kb = os.path.getsize(OUTPUT_MD) / 1024
    print(f"Generated markdown file size: {file_size_kb:.1f} KB")


if __name__ == "__main__":
    export_history()
