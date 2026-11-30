"""Validate explicit optional runtime artifacts; never search personal installs."""
from pathlib import Path
from importlib.metadata import version
import subprocess

from .storage import RuntimeErrorBase, read_json, sha256, write_json

NODE_VERSION = 'v24.22.1'
DSH_VERSION = '0.2.2-rc.1'
SDK_VERSION = '0.2.1rc2'
MCP_VERSION = '2.3.0'
ROOT = Path(__file__).resolve().parents[1]
PROFILES = Path(__file__).parent / 'profiles'


def inspect(node, dsh_bin):
    node, dsh_bin = Path(node).resolve(), Path(dsh_bin).resolve()
    package = dsh_bin.parent.parent / 'package.json'
    lock = dsh_bin.parents[4] / 'package-lock.json'
    if not node.is_file() or not dsh_bin.is_file() or not lock.is_file():
        raise RuntimeErrorBase('需要显式Node、DSH lib/bin.js及安装根package-lock.json')
    detected_node = subprocess.check_output([str(node), '--version'], text=True, timeout=15).strip()
    if (detected_node, read_json(package).get('version'), version('deepseek-harness-sdk'), version('mcp')) != (
            NODE_VERSION, DSH_VERSION, SDK_VERSION, MCP_VERSION):
        raise RuntimeErrorBase('可选运行时版本与已验证组合不符，拒绝启动')
    return {'schema': 1, 'node': str(node), 'dsh_bin': str(dsh_bin),
            'node_version': detected_node, 'dsh_version': DSH_VERSION,
            'sdk_version': SDK_VERSION, 'mcp_version': MCP_VERSION,
            'artifacts': {str(path): sha256(path) for path in [node, dsh_bin, package, lock]},
            'profiles': {mode: sha256(PROFILES / (mode + '.patch.yml')) for mode in ['write', 'readonly']},
            'provider': 'deepseek-official', 'model': 'deepseek-flash',
            'endpoint': 'https://api.deepseek.com/anthropic'}


def configure(node, dsh_bin, output):
    if Path(output).exists():
        raise RuntimeErrorBase('配置已存在；请使用新文件，避免静默改变已验证组合')
    data = inspect(node, dsh_bin)
    write_json(output, data)
    return data


def validate(path):
    data = read_json(path)
    if data != inspect(data['node'], data['dsh_bin']):
        raise RuntimeErrorBase('运行时／profile摘要与配置不符；先检查差异再显式配置新组合')
    return data
