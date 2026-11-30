"""Books_Converter 配置文件。

从 .env 文件或环境变量读取配置。
复制 .env.example 为 .env，填入你的 API Key 即可使用。
"""

import os
from pathlib import Path


def _load_dotenv():
    """从项目根目录的 .env 文件加载环境变量（不覆盖已有的）"""
    env_path = Path(__file__).parent / ".env"
    if not env_path.exists():
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


def _env_bool(key: str, default: bool = True) -> bool:
    val = os.environ.get(key, str(default).lower())
    return val.lower() in ("true", "1", "yes")


# ============================================================
# API 密钥
# ============================================================
MINERU_TOKEN = _env("MINERU_TOKEN")
DEEPSEEK_API_KEY = _env("DEEPSEEK_API_KEY")
DEEPSEEK_BASE_URL = _env("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = _env("DEEPSEEK_MODEL", "deepseek-v4-flash")

# ============================================================
# 默认输出路径
# ============================================================
DEFAULT_OUTPUT_DIR = _env("DEFAULT_OUTPUT_DIR", str(Path(__file__).parent / "output"))

# ============================================================
# OCR 引擎（Stage 1）：mineru / paddleocr / vlm / unlimited_ocr
# ============================================================
OCR_PROVIDER = _env("OCR_PROVIDER", "mineru")

# ============================================================
# VLM 逐页阅读引擎（多模态直读；调研/实验见 wiki/06-vlm-pipeline.md）
# ============================================================
VLM_API_KEY = _env("VLM_API_KEY")
VLM_BASE_URL = _env("VLM_BASE_URL", "https://api.z.ai/api/paas/v4")
VLM_MODEL = _env("VLM_MODEL", "glm-5.3-flash")
VLM_REASONING = _env("VLM_REASONING", "low")  # glm-5.3-flash 思考恒开，low 即最优
# 图片区域定位：复用转写模型出粗框 + 本地光栅重裁收边（零额外 key，无独立定位模型）
VLM_WORKERS = int(_env("VLM_WORKERS", "4"))
VLM_DPI = int(_env("VLM_DPI", "150"))

# ============================================================
# MinerU 参数
# ============================================================
MINERU_MODEL = _env("MINERU_MODEL", "vlm")
MINERU_LANGUAGE = _env("MINERU_LANGUAGE", "ch")
MINERU_TIMEOUT = int(_env("MINERU_TIMEOUT", "900"))
MINERU_ENABLE_FORMULA = _env_bool("MINERU_ENABLE_FORMULA", True)
MINERU_ENABLE_TABLE = _env_bool("MINERU_ENABLE_TABLE", True)

# ============================================================
# PaddleOCR-VL 参数（百度 AI Studio 异步 job API，免费 3000 页/天/模型）
# ============================================================
PADDLEOCR_API_URL = _env("PADDLEOCR_API_URL",
                         "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs")
PADDLEOCR_TOKEN = _env("PADDLEOCR_TOKEN")
PADDLEOCR_MODEL = _env("PADDLEOCR_MODEL", "PaddleOCR-VL-1.6")
PADDLEOCR_TIMEOUT = int(_env("PADDLEOCR_TIMEOUT", "900"))

# ============================================================
# Unlimited-OCR 2 云 API 参数（百度智能云「文档解析（Unlimited-OCR）」）
# 文档: https://cloud.baidu.com/doc/OCR/s/fmr1p39gb
# AK/SK 从百度智能云控制台创建应用获取；2026-11官方为新认证用户2000页/月，实际以控制台为准
# ============================================================
UNLIMITED_OCR_AK = _env("UNLIMITED_OCR_AK")
UNLIMITED_OCR_SK = _env("UNLIMITED_OCR_SK")
UNLIMITED_OCR_API_URL = _env("UNLIMITED_OCR_API_URL", "https://aip.baidubce.com")
UNLIMITED_OCR_TIMEOUT = int(_env("UNLIMITED_OCR_TIMEOUT", "900"))
UNLIMITED_OCR_POLL_INTERVAL = float(_env("UNLIMITED_OCR_POLL_INTERVAL", "5"))

# ============================================================
# 结构分析参数（分块推理的动态分块目标页数）
# ============================================================
CHUNK_SIZE = int(_env("CHUNK_SIZE", "12"))

# 全局一致性定级（清洗后的全书标题表一次 LLM 定级，锚点校验；false 关闭）
GLOBAL_LEVEL_PASS = _env_bool("GLOBAL_LEVEL_PASS", True)
