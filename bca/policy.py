"""bca/policy.py — source_text_policy（源字错更正力度）三档解析器。

用户 2026-10-30 拍板：源字错的更正力度是**用户设置**（silent / conservative 默认 /
aggressive），不是 BCA 替用户决定（见 docs/BCA-修复边界与责任分层.md §6）。

本模块是唯一权威来源（避免 diagnose / 写工具两处各自定义漂移）：
- `POLICY_CHOICES`：三档合法值；
- `resolve_source_text_policy(ctx=None, params=None) -> (policy, source)`：
  优先级 **工具参数 > 环境变量 BCA_SOURCE_TEXT_POLICY > 会话文件
  <run_dir>/bca_session.json 的 source_text_policy 字段 > 默认 conservative**；
  source ∈ {param, env, session, default}；非法值一律抛 BcaError（失败方向=不动作，
  不猜、不静默降级）。`None` / 空环境变量 / 会话字段 null 视为"未设置"，继续向下降级；
- `POLICY_NOTES`：三档行为说明（diagnose 返回、README/文档共用）。

三条硬约束（任何档位都不变，见边界文档 §6.2）：
1. 只作用于**源字错**（笔误/OCR 偶发错字）；加工损伤 / 结构错误 / 生成失败照修，
   **不受此开关影响**；
2. 即使 aggressive 也**禁止生成式猜补**：只能"从页面图像/冗余材料原样取回"，
   证据不清就降回保守；
3. 任何删减禁止；每次修改留 diff + 备份 + 回滚（写工具闸门见 mutate_tools.popo_update）。

GUI 高级设置后置到产品化；本轮只落工具接口。
"""

from __future__ import annotations

import os
from pathlib import Path

from .context import BcaError, DEFAULT_POLICY, SESSION_NAME, read_json

#: 三档合法值（唯一来源；diagnose / popo_update / 文档都引用这里）
POLICY_CHOICES = ("silent", "conservative", "aggressive")

#: 环境变量名（优先级仅次于工具参数）
ENV_VAR = "BCA_SOURCE_TEXT_POLICY"

#: 档位来源（回显给调用方，便于审计"这次是谁定的力度"）
POLICY_SOURCES = ("param", "env", "session", "default")

#: 三档行为口径（diagnose 按生效档位返回其一）
POLICY_NOTES = {
    "silent": (
        "silent（静默）：源字错不标注、不修改，当没这回事；零成本，适合只想尽快拿书。"
    ),
    "conservative": (
        "conservative（保守保留，默认）：源字错不改；只在明显可疑处（人名/数字/标题/"
        "页眉，或与页面图像明显不符）标注。加工损伤/结构错误/生成失败不受影响，照修。"
    ),
    "aggressive": (
        "aggressive（积极纠正）：仅对影响大且能由页面图像确证的源字错做**原样恢复**"
        "（人名/数字/标题/页眉/章节名），逐条留证据与 diff；禁止生成式猜补，证据不清就降回保守。"
        "加工损伤/结构错误/生成失败不受影响，照修。"
    ),
}


def _checked(value, source_label):
    """校验一个策略值：必须是三档字符串之一，否则 BcaError（不静默降级）。"""
    if not isinstance(value, str):
        raise BcaError(
            "source_text_policy 必须是字符串 {}（来源：{}），收到 {!r}".format(
                "/".join(POLICY_CHOICES), source_label, value))
    text = value.strip()
    if text not in POLICY_CHOICES:
        raise BcaError(
            "source_text_policy 必须是 {}，收到 {!r}（来源：{}）；"
            "非法值拒绝动作，不静默降级".format(
                "/".join(POLICY_CHOICES), value, source_label))
    return text


def _session_value(ctx):
    """读会话文件里的 source_text_policy 原始值；没有会话/文件/字段返回 None。"""
    run_dir = getattr(ctx, "run_dir", None)
    if run_dir is None:
        return None, None
    session_path = Path(run_dir) / SESSION_NAME
    if not session_path.is_file():
        return None, session_path
    data = read_json(session_path)  # 坏 JSON 抛 BcaError：失败方向=不动作
    if not isinstance(data, dict):
        raise BcaError("会话文件顶层必须是 JSON 对象: {}".format(session_path))
    if "source_text_policy" not in data:
        return None, session_path
    raw = data.get("source_text_policy")
    if raw is None:
        return None, session_path
    return raw, session_path


def resolve_source_text_policy(ctx=None, params=None):
    """解析生效的源字错更正力度。

    返回 `(policy, source)`：
    - policy ∈ `POLICY_CHOICES`；
    - source ∈ `POLICY_SOURCES`（param/env/session/default），用于审计与回显。

    优先级：工具参数 > 环境变量 BCA_SOURCE_TEXT_POLICY > 会话文件
    <run_dir>/bca_session.json 的 source_text_policy > 默认 conservative。
    显式 `None`、空环境变量、会话字段 null 都视为"未设置"并继续向下降级；
    其余非法值（含空串/四档之外/非字符串）一律 BcaError。
    """
    if isinstance(params, dict):
        raw = params.get("source_text_policy")
        if raw is not None:
            return _checked(raw, "工具参数"), "param"

    raw_env = os.environ.get(ENV_VAR)
    if raw_env is not None and raw_env.strip():
        return _checked(raw_env, "环境变量 {}".format(ENV_VAR)), "env"

    raw_session, session_path = _session_value(ctx)
    if raw_session is not None:
        return _checked(
            raw_session, "会话文件 {}".format(session_path)), "session"

    return DEFAULT_POLICY, "default"
