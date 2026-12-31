import base64
import binascii
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import wave

_DEFAULT_CLI = Path(".codex/plugins/cache/handy-voice/handy-voice/2.0.0/bin/handy-voice.mjs")
_SAMPLE_RATE = 16000
_MIN_FRAMES = 4000
_MAX_FRAMES = 720000
_STATUS_TIMEOUT = 10
_TRANSCRIBE_TIMEOUT = 120
_TRANSCRIBE_LOCK = threading.Lock()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


class _VoiceError(Exception):
    pass


def _cli_path() -> Path:
    configured = os.environ.get("ARTDESK_HANDY_CLI")
    if configured:
        path = Path(configured)
        if (
            not path.is_absolute()
            or path.name.lower() != "handy-voice.mjs"
            or path.parent.name.lower() != "bin"
        ):
            raise _VoiceError("语音插件路径配置无效，请检查语音插件设置")
        return path
    return Path.home() / _DEFAULT_CLI


def _runtime() -> tuple[str, Path]:
    cli = _cli_path()
    if not cli.is_file():
        raise _VoiceError("未找到 Handy Voice 插件，请确认已正确安装")
    node = shutil.which("node")
    if not node:
        raise _VoiceError("未找到 Node.js，请先安装 Node.js")
    return node, cli


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        creationflags=_NO_WINDOW,
        check=False,
    )


def status() -> dict:
    try:
        node, cli = _runtime()
        result = _run([node, str(cli), "status", "--json"], _STATUS_TIMEOUT)
        if getattr(result, "returncode", 1) != 0:
            return {"ready": False, "message": "语音服务尚未就绪，请检查 Handy Voice 安装或配置"}
        check = json.loads(getattr(result, "stdout", None))
        if not isinstance(check, dict) or check.get("installed") is False:
            return {"ready": False, "message": "未检测到 Handy 桌面端，请先安装并配置模型"}
    except _VoiceError as exc:
        return {"ready": False, "message": str(exc)}
    except subprocess.TimeoutExpired:
        return {"ready": False, "message": "语音服务状态检测超时，请稍后重试"}
    except (TypeError, ValueError):
        return {"ready": False, "message": "语音服务返回的状态无法识别"}
    except Exception:
        return {"ready": False, "message": "语音服务暂不可用，请稍后重试"}
    return {"ready": True, "message": "已找到 Handy 和语音插件，仍需在 Handy 中选好识别模型"}


def _decode_pcm(data: object) -> bytes:
    if not isinstance(data, dict):
        raise _VoiceError("请求数据格式不正确")
    raw = data.get("pcm")
    if not isinstance(raw, str):
        raise _VoiceError("缺少有效的录音数据")
    try:
        pcm = base64.b64decode(raw.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError):
        raise _VoiceError("录音数据不是有效的 Base64 编码") from None
    if len(pcm) % 2:
        raise _VoiceError("录音数据格式不正确，应为 16kHz 单声道 16 位 PCM")
    frames = len(pcm) // 2
    if frames < _MIN_FRAMES or frames > _MAX_FRAMES:
        raise _VoiceError("录音时长需在 0.25 到 45 秒之间")
    return pcm


def _write_wav(path: str, pcm: bytes) -> None:
    with wave.open(path, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(_SAMPLE_RATE)
        output.writeframes(pcm)


def _transcribe_pcm(node: str, cli: Path, pcm: bytes) -> str:
    try:
        with tempfile.TemporaryDirectory(prefix="artdesk-voice-") as folder:
            wav_path = os.path.join(folder, "voice.wav")
            _write_wav(wav_path, pcm)
            result = _run([node, str(cli), "transcribe", wav_path], _TRANSCRIBE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise _VoiceError("语音识别超时，请缩短录音后重试") from None
    except Exception:
        raise _VoiceError("语音识别失败，请确认 Handy Voice 可用") from None
    if getattr(result, "returncode", 1) != 0:
        raise _VoiceError("语音识别失败，请稍后重试或检查 Handy Voice 状态")
    text = getattr(result, "stdout", None)
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    if not isinstance(text, str):
        raise _VoiceError("语音识别结果格式异常")
    return text.strip()


def transcribe(data: dict) -> dict:
    try:
        pcm = _decode_pcm(data)
    except _VoiceError as exc:
        raise ValueError(str(exc)) from None
    except Exception:
        raise ValueError("请求数据格式不正确") from None
    if not _TRANSCRIBE_LOCK.acquire(blocking=False):
        raise ValueError("语音识别正在进行中，请稍后再试")
    try:
        node, cli = _runtime()
        text = _transcribe_pcm(node, cli, pcm)
    except _VoiceError as exc:
        raise ValueError(str(exc)) from None
    except Exception:
        raise ValueError("语音识别失败，请稍后重试") from None
    finally:
        _TRANSCRIBE_LOCK.release()
    return {"text": text}
