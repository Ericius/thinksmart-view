#!/usr/bin/env bash
set -euo pipefail

UID_NUM="$(id -u)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VISION_DIR="$(cd "$SCRIPT_DIR/../study-vision" 2>/dev/null && pwd || echo "")"
VOICE_LOG_DIR="$HOME/Library/Logs/xiaozhi-voice"
VISION_LOG_DIR="$HOME/Library/Logs/study-vision"
if [ -f "$SCRIPT_DIR/.env.json" ]; then
  eval "$(python3 -c 'import json,os,shlex,sys,urllib.parse
d=json.load(open(sys.argv[1]))
for k in ("GATEWAY_CONFIG_FILE","GATEWAY_STUDY_UPSTREAM","STUDY_VISION_LLM_PORT","STUDY_VISION_PORT"):
    if k in d and d[k] is not None:
        v=os.path.expanduser(str(d[k])) if k=="GATEWAY_CONFIG_FILE" else str(d[k])
        print(f"{k}={shlex.quote(v)}")
tu=str(d.get("TRANSLATION_LLM_URL") or "")
tp=urllib.parse.urlsplit(tu).port if tu else None
if tp:
    print(f"_ENV_HY_MT2_PORT={tp}")
su=str(d.get("GATEWAY_STUDY_UPSTREAM") or "")
sp=urllib.parse.urlsplit(su).port if su else None
if sp:
    print(f"_ENV_VISION_PORT={sp}")
' "$SCRIPT_DIR/.env.json" 2>/dev/null || true)"
fi
if [ -n "$VISION_DIR" ] && [ -f "$VISION_DIR/.env.json" ]; then
  eval "$(python3 -c 'import json,shlex,sys,urllib.parse
d=json.load(open(sys.argv[1]))
for k in ("STUDY_VISION_LLM_PORT","STUDY_VISION_PORT"):
    if k in d and d[k] is not None:
        print(f"{k}={shlex.quote(str(d[k]))}")
lu=str(d.get("STUDY_VISION_LLM") or "")
lp=urllib.parse.urlsplit(lu).port if lu else None
if lp:
    print(f"_ENV_VISION_LLM_PORT={lp}")
' "$VISION_DIR/.env.json" 2>/dev/null || true)"
fi
GW_CFG_FILE="${GATEWAY_CONFIG_FILE:-$HOME/.config/thinksmart-voice/public_gateway.json}"
GW_CFG_FILE="${GW_CFG_FILE/#\~/$HOME}"
if [ -z "${GATEWAY_PORT:-}" ] && [ -f "$GW_CFG_FILE" ]; then
  GATEWAY_PORT="$(python3 -c 'import json,os,sys; print(json.load(open(os.path.expanduser(sys.argv[1]))).get("port", 8080))' "$GW_CFG_FILE" 2>/dev/null || echo 8080)"
fi
GATEWAY_PORT="${GATEWAY_PORT:-8080}"
HY_MT2_PORT="${HY_MT2_PORT:-${_ENV_HY_MT2_PORT:-8082}}"
VISION_LLM_PORT="${STUDY_VISION_LLM_PORT:-${_ENV_VISION_LLM_PORT:-8083}}"
VISION_PORT="${STUDY_VISION_PORT:-${_ENV_VISION_PORT:-8084}}"

cmd="${1:-status}"
target="${2:-}"

label_for() {
  local role="$1"
  local fallback=""
  case "$role" in
    voice)      fallback="com.thinksmart.voice" ;;
    tts2)       fallback="com.thinksmart.voice-tts2" ;;
    gateway)    fallback="com.thinksmart.gateway" ;;
    hy-mt2)     fallback="com.thinksmart.hy-mt2" ;;
    vision-llm) fallback="com.thinksmart.study-vision-llm" ;;
    vision)     fallback="com.thinksmart.study-vision-bridge" ;;
    *)          echo "Unknown service: $role (expected voice|tts2|gateway|hy-mt2|vision-llm|vision|all)" >&2; exit 1 ;;
  esac
  if [ -f "$HOME/Library/LaunchAgents/${fallback}.plist" ]; then
    echo "$fallback"
    return 0
  fi
  local found
  found="$(python3 -c 'import pathlib,plistlib,sys
role,hy_p,vl_p=sys.argv[1],sys.argv[2],sys.argv[3]
la=pathlib.Path.home()/"Library"/"LaunchAgents"
for p in sorted(la.glob("*.plist")):
    if p.is_symlink(): continue
    try: pl=plistlib.loads(p.read_bytes())
    except Exception: continue
    if not isinstance(pl,dict): continue
    lbl=str(pl.get("Label") or p.stem).strip()
    args=" ".join(str(x) for x in (pl.get("ProgramArguments") or []))
    env=pl.get("EnvironmentVariables") or {}
    if role=="voice" and "server.py" in args and "tts2" not in lbl and str(env.get("PORT","8010"))=="8010": print(lbl); break
    if role=="tts2" and "server.py" in args and ("tts2" in lbl or str(env.get("PORT",""))=="8011"): print(lbl); break
    if role=="gateway" and "public_gateway.py" in args: print(lbl); break
    if role=="vision" and "vision_bridge.py" in args: print(lbl); break
    if role=="hy-mt2" and "llama-server" in args and ("hy-mt" in lbl.lower() or "hy-mt" in args.lower() or f" {hy_p} " in f" {args} "): print(lbl); break
    if role=="vision-llm" and "llama-server" in args and ("vision" in lbl.lower() or "qwen" in args.lower() or f" {vl_p} " in f" {args} "): print(lbl); break
' "$role" "$HY_MT2_PORT" "$VISION_LLM_PORT" 2>/dev/null || true)"
  echo "${found:-$fallback}"
}

targets_for() {
  local default_t="$1"
  local t="${target:-$default_t}"
  if [ "$t" = "all" ]; then
    echo "voice tts2 gateway hy-mt2 vision-llm vision"
  else
    echo "$t"
  fi
}

skip_optional_missing() {
  local s="$1"
  if [ "$s" = "hy-mt2" ]; then
    if [ ! -x /opt/homebrew/bin/llama-server ] || ! compgen -G "$SCRIPT_DIR/models/hy-mt2/*.gguf" >/dev/null 2>&1; then
      echo "Skipping optional ${s}: /opt/homebrew/bin/llama-server or models/hy-mt2/*.gguf not found"
      return 0
    fi
  fi
  if [ "$s" = "vision-llm" ]; then
    if [ ! -x /opt/homebrew/bin/llama-server ] || [ -z "$VISION_DIR" ] || [ ! -f "$VISION_DIR/models/mmproj-F16.gguf" ] || ! compgen -G "$VISION_DIR/models/Qwen*.gguf" >/dev/null 2>&1; then
      echo "Skipping optional ${s}: /opt/homebrew/bin/llama-server, Qwen*.gguf, or mmproj-F16.gguf not found"
      return 0
    fi
  fi
  return 1
}

bootout_and_wait() {
  local lbl="$1"
  launchctl bootout "gui/${UID_NUM}/${lbl}" 2>/dev/null || true
  local i=0
  while [ "$i" -lt 15 ] && launchctl print "gui/${UID_NUM}/${lbl}" >/dev/null 2>&1; do
    sleep 0.2
    i=$((i + 1))
  done
}

sync_vision_llm_plist() {
  local s="$1" plist="$2" target_lbl="${3:-com.thinksmart.study-vision-llm}"
  [ "$s" = "vision-llm" ] && [ -f "$plist" ] && [ -n "$VISION_DIR" ] || return 0
  for m_chk in "Qwen3.5-9B-Q8_0.gguf" "Qwen3.5-9B-Q4_K_M.gguf" "Qwen3.5-4B-Q8_0.gguf"; do
    if grep -Fq "$m_chk" "$plist" && [ -f "$VISION_DIR/models/$m_chk" ]; then
      return 0
    fi
  done
  local chosen=""
  for m_cand in "Qwen3.5-9B-Q8_0.gguf" "Qwen3.5-9B-Q4_K_M.gguf" "Qwen3.5-4B-Q8_0.gguf"; do
    if [ -f "$VISION_DIR/models/$m_cand" ]; then
      chosen="$m_cand"
      break
    fi
  done
  [ -n "$chosen" ] || return 0
  if ! grep -Fq "$chosen" "$plist"; then
    local py_bin="python3"
    [ -x "$SCRIPT_DIR/.venv/bin/python" ] && py_bin="$SCRIPT_DIR/.venv/bin/python"
    "$py_bin" -B - "$plist" "$chosen" <<'PY'
import re, sys
p, chosen = sys.argv[1], sys.argv[2]
txt = open(p, 'r', encoding='utf-8').read()
new_txt = re.sub(r'Qwen3\.5-(?:9B-Q(?:4_K_M|8_0)|4B-Q8_0)\.gguf', chosen, txt)
if new_txt != txt:
    open(p, 'w', encoding='utf-8').write(new_txt)
PY
    bootout_and_wait "$target_lbl"
  fi
}

case "$cmd" in
  start)
    mkdir -p "$VOICE_LOG_DIR" "$VISION_LOG_DIR"
    for s in $(targets_for voice); do
      if skip_optional_missing "$s"; then
        continue
      fi
      lbl="$(label_for "$s")"
      plist="$HOME/Library/LaunchAgents/${lbl}.plist"
      if [ ! -f "$plist" ]; then
        echo "Missing LaunchAgent plist: $plist (run mac-companion/install-mac.sh first)" >&2
        exit 1
      fi
      sync_vision_llm_plist "$s" "$plist" "$lbl"
      launchctl bootstrap "gui/${UID_NUM}" "$plist" 2>/dev/null || launchctl kickstart -k "gui/${UID_NUM}/${lbl}"
      echo "Started ${lbl}"
    done
    ;;
  stop)
    for s in $(targets_for voice); do
      lbl="$(label_for "$s")"
      bootout_and_wait "$lbl"
      echo "Stopped ${lbl}"
    done
    ;;
  restart)
    mkdir -p "$VOICE_LOG_DIR" "$VISION_LOG_DIR"
    for s in $(targets_for voice); do
      if skip_optional_missing "$s"; then
        continue
      fi
      lbl="$(label_for "$s")"
      plist="$HOME/Library/LaunchAgents/${lbl}.plist"
      sync_vision_llm_plist "$s" "$plist" "$lbl"
      if launchctl print "gui/${UID_NUM}/${lbl}" >/dev/null 2>&1; then
        launchctl kickstart -k "gui/${UID_NUM}/${lbl}"
      else
        if [ ! -f "$plist" ]; then
          echo "Missing LaunchAgent plist: $plist (run mac-companion/install-mac.sh first)" >&2
          exit 1
        fi
        launchctl bootstrap "gui/${UID_NUM}" "$plist"
      fi
      echo "Restarted ${lbl}"
    done
    ;;
  status)
    for s in $(targets_for all); do
      case "$s" in
        voice)
          printf "[voice      :8010 ] "
          curl -fsS --max-time 3 http://127.0.0.1:8010/health || printf "not responding"
          echo ""
          ;;
        tts2)
          printf "[tts2       :8011 ] "
          curl -fsS --max-time 3 http://127.0.0.1:8011/health || printf "not responding"
          echo ""
          ;;
        gateway)
          printf "[gateway    :%s ] " "$GATEWAY_PORT"
          curl -fsS --max-time 3 "http://127.0.0.1:${GATEWAY_PORT}/health" || printf "not responding"
          echo ""
          ;;
        hy-mt2)
          printf "[hy-mt2     :%s ] " "$HY_MT2_PORT"
          curl -fsS --max-time 3 "http://127.0.0.1:${HY_MT2_PORT}/health" || printf "not responding (optional / idle-asleep)"
          echo ""
          ;;
        vision-llm)
          printf "[vision-llm :%s ] " "$VISION_LLM_PORT"
          curl -fsS --max-time 3 "http://127.0.0.1:${VISION_LLM_PORT}/health" || printf "not responding (optional / remote / idle-asleep)"
          echo ""
          ;;
        vision)
          printf "[vision     :%s ] " "$VISION_PORT"
          curl -fsS --max-time 3 "http://127.0.0.1:${VISION_PORT}/study/health" || printf "not responding"
          echo ""
          ;;
        *)
          label_for "$s" >/dev/null
          ;;
      esac
    done
    ;;
  logs)
    tail_logs() {
      local n="$1"
      shift
      local existing=()
      local f
      for f in "$@"; do
        [ -f "$f" ] && existing+=("$f")
      done
      if [ "${#existing[@]}" -eq 0 ]; then
        echo "(no log files generated yet)"
        return 0
      fi
      tail -n "$n" "${existing[@]}"
    }
    case "${target:-voice}" in
      voice)      tail_logs 50 "$VOICE_LOG_DIR/server.out.log" "$VOICE_LOG_DIR/server.err.log" ;;
      tts2)       tail_logs 50 "$VOICE_LOG_DIR/tts2.out.log" "$VOICE_LOG_DIR/tts2.err.log" ;;
      gateway)    tail_logs 50 "$VOICE_LOG_DIR/gateway.out.log" "$VOICE_LOG_DIR/gateway.err.log" ;;
      hy-mt2)     tail_logs 50 "$VOICE_LOG_DIR/hy-mt2.out.log" "$VOICE_LOG_DIR/hy-mt2.err.log" ;;
      vision-llm) tail_logs 50 "$VISION_LOG_DIR/llm.out.log" "$VISION_LOG_DIR/llm.err.log" ;;
      vision)     tail_logs 50 "$VISION_LOG_DIR/bridge.out.log" "$VISION_LOG_DIR/bridge.err.log" ;;
      all)
        shopt -s nullglob
        tail_logs 25 "$VOICE_LOG_DIR/"*.log "$VISION_LOG_DIR/"*.log
        ;;
      *)          label_for "$target" >/dev/null ;;
    esac
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|status|logs} [voice|tts2|gateway|hy-mt2|vision-llm|vision|all]"
    exit 1
    ;;
esac
