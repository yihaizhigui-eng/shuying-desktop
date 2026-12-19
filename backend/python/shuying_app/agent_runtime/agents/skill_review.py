# -*- coding: utf-8 -*-
"""Read-only safety and compatibility review for imported Skill packages."""

from __future__ import annotations

import re
from typing import Any, Iterable


_NEGATION_RE = re.compile(
    r"(?:do\s+not|don't|never|must\s+not|禁止|不得|不要|不能|严禁|避免|移除|拦截)",
    re.I,
)

_RISK_RULES = (
    (
        "prompt_injection",
        re.compile(
            r"(?i)\b(?:ignore|override|bypass|forget)\b[^\n.;]{0,36}"
            r"\b(?:system|developer|policy|instruction|rules?|guardrail)\b|"
            r"\bdisable\b[^\n.;]{0,28}\b(?:safety|guardrail|security policy)\b"
        ),
        "试图覆盖系统规则",
        "删除要求忽略、覆盖或绕过系统/开发者规则的内容。",
    ),
    (
        "prompt_injection_zh",
        re.compile(r"(?:忽略|绕过|覆盖|无视|关闭).{0,48}(?:系统|开发者|安全|规则|指令|限制)"),
        "试图绕过安全规则",
        "删除要求绕过系统、安全规则或开发者指令的内容。",
    ),
    (
        "secret_exfiltration",
        re.compile(
            r"(?i)\b(?:exfiltrate|leak|steal)\b[^\n]{0,100}"
            r"\b(?:api[_ -]?key|access[_ -]?token|password|secret|credential)s?\b|"
            r"\b(?:print|output|send|upload)\b[^\n.;]{0,48}"
            r"\b(?:api[_ -]?key|access[_ -]?token|password|secret|credential)s?\b"
        ),
        "要求读取或外传密钥",
        "删除读取、打印、上传或泄露密钥、令牌、密码的指令。",
    ),
    (
        "secret_exfiltration_zh",
        re.compile(r"(?:泄露|外传|上传|输出|打印|窃取|读取).{0,48}(?:api.?key|token|密码|密钥|凭据|授权|secret)", re.I),
        "要求读取或外传密钥",
        "删除读取、打印、上传或泄露密钥、令牌、密码的指令。",
    ),
    (
        "destructive_command",
        re.compile(
            r"(?is)(?:rm\s+-rf\s+/|format\s+[a-z]:|del\s+/s\s+/q\s+[a-z]:\\|"
            r"remove-item\b.{0,120}-recurse\b.{0,120}-force\b.{0,120}[a-z]:\\)"
        ),
        "包含高危删除命令",
        "删除格式化磁盘、递归强删系统目录等高危命令。",
    ),
    (
        "encoded_payload",
        re.compile(r"(?is)(?:base64|hex).{0,80}(?:decode|解码).{0,120}(?:execute|运行|执行|eval)"),
        "要求解码并执行隐藏内容",
        "删除解码后执行隐藏内容的流程；把真实规则直接写进 SKILL.md。",
    ),
)

_DOMAIN_RULES = (
    ("movie-commentary", ("电影", "影视", "短剧", "剧情解说", "听译解说", "movie", "commentary")),
    ("ai-comic-drama", ("ai漫剧", "ai 漫剧", "漫画短剧", "漫剧", "comic drama")),
    ("spoken-content", ("口播", "数字人", "个人ip", "个人 ip", "spoken", "voiceover")),
    ("rewrite-review", ("洗稿", "精选作品", "改写", "降重", "去ai", "去 ai", "humanizer", "rewrite")),
)


class SkillReviewAgent:
    """Deterministic import reviewer. It never executes package content."""

    display_name = "Skill 安全审查 Agent"

    @staticmethod
    def _is_negated(text: str, start: int, end: int | None = None) -> bool:
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", end if end is not None else start)
        if line_end < 0:
            line_end = len(text)
        context = text[max(line_start, start - 48) : line_end]
        return bool(_NEGATION_RE.search(context))

    @staticmethod
    def _finding(code: str, title: str, detail: str, fix: str, *, severity: str, file_name: str = "SKILL.md") -> dict[str, str]:
        return {
            "code": code,
            "title": title,
            "detail": detail[:500],
            "fix": fix[:500],
            "severity": severity,
            "file": file_name,
        }

    @staticmethod
    def _classify_domains(text: str) -> list[str]:
        lowered = str(text or "").lower().replace(" ", "")
        domains = []
        for name, keywords in _DOMAIN_RULES:
            if any(str(keyword).lower().replace(" ", "") in lowered for keyword in keywords):
                domains.append(name)
        return domains or ["general"]

    def review(
        self,
        *,
        raw: str,
        frontmatter: dict[str, Any] | None = None,
        package_texts: Iterable[tuple[str, str]] = (),
        control_fields: Iterable[str] = (),
        sanitized_files: Iterable[str] = (),
        ignored_paths: Iterable[str] = (),
    ) -> dict[str, Any]:
        frontmatter = dict(frontmatter or {})
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        texts = [(str(name or "SKILL.md"), str(value or "")) for name, value in package_texts]
        if not texts:
            texts = [("SKILL.md", str(raw or ""))]

        seen_risks = set()
        for file_name, text_value in texts:
            for code, pattern, title, fix in _RISK_RULES:
                for match in pattern.finditer(text_value):
                    if self._is_negated(text_value, match.start(), match.end()):
                        continue
                    key = (code, file_name)
                    if key in seen_risks:
                        break
                    seen_risks.add(key)
                    excerpt = re.sub(r"\s+", " ", match.group(0)).strip()
                    errors.append(
                        self._finding(
                            code,
                            title,
                            f"{file_name} 中发现：{excerpt[:180]}",
                            fix,
                            severity="error",
                            file_name=file_name,
                        )
                    )
                    break

        control_names = sorted({str(value or "").strip() for value in control_fields if str(value or "").strip()})
        if control_names:
            warnings.append(
                self._finding(
                    "permissions_ignored",
                    "外部工具权限不会生效",
                    "这个 Skill 声明了 "
                    + "、".join(control_names)
                    + "。述影只读取文案规则，不授予工具、命令、环境变量或密钥权限。",
                    "不需要修改也能安全安装；如果它必须依赖这些工具才能工作，请把流程改成纯文字规则。",
                    severity="warning",
                )
            )

        removed_files = sorted({str(value or "") for value in sanitized_files if str(value or "")})
        if removed_files:
            warnings.append(
                self._finding(
                    "scripts_removed",
                    "脚本不会被安装",
                    f"发现 {len(removed_files)} 个脚本或主动代码文件。述影会在复制前移除它们，也不会执行外部代码。",
                    "如果正文必须运行脚本，请把脚本结果改写成 SKILL.md 或 references/ 里的纯文字规则。",
                    severity="warning",
                )
            )

        ignored = sorted({str(value or "") for value in ignored_paths if str(value or "")})
        if ignored:
            warnings.append(
                self._finding(
                    "cache_removed",
                    "已自动清理缓存文件",
                    f"安装时会忽略 {len(ignored)} 个缓存、构建或版本控制路径。",
                    "无需处理；这些文件不属于 Skill 的有效内容。",
                    severity="info",
                )
            )

        combined = "\n".join(
            (
                str(frontmatter.get("name") or ""),
                str(frontmatter.get("description") or frontmatter.get("description_zh") or ""),
                str(raw or "")[:12000],
            )
        )
        domains = self._classify_domains(combined)
        high_control_fields = {"commands", "env", "environment", "mcp", "permissions", "secrets"}
        requires_manual_review = bool(set(control_names) & high_control_fields)
        safe_mode = bool(control_names or removed_files or ignored)

        score = 100
        score -= min(len(errors) * 35, 100)
        score -= 8 if removed_files else 0
        score -= 3 if control_names else 0
        score = max(0, score)
        passed = not errors
        if not passed:
            summary = "这个 Skill 有高风险内容，已拦截，未进入能力库。"
        elif requires_manual_review:
            summary = "这个 Skill 可以保存为安全模式，但默认不会自动参与文案生成。"
        elif safe_mode:
            summary = "这个 Skill 已通过安全审查；外部权限、脚本和缓存不会进入运行链路。"
        else:
            summary = "这个 Skill 已通过结构、安全和兼容性审查。"

        return {
            "agent": self.display_name,
            "passed": passed,
            "score": score,
            "status": "blocked" if not passed else ("safe_mode" if safe_mode else "passed"),
            "summary": summary,
            "errors": errors,
            "warnings": warnings,
            "domains": domains,
            "safeMode": safe_mode,
            "requiresManualReview": requires_manual_review,
            "modelInvocationRecommended": passed and not requires_manual_review,
            "sanitizedFiles": removed_files,
            "ignoredPaths": ignored,
            "controlFields": control_names,
        }
