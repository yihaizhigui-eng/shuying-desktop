# -*- coding: utf-8 -*-
"""Video copywriting prewrite review prompt formatter."""

from __future__ import annotations


class VideoCopywritingPrewriteReviewPromptMixin:
    def format_video_copywriting_prewrite_review_for_prompt(self, review):
        if not isinstance(review, dict) or not review:
            return ""
        role_context = review.get("role_context") or {}
        roles = self.normalize_video_copywriting_review_roles(review.get("verified_roles") or role_context.get("roles") or [])
        aliases = review.get("role_aliases") if isinstance(review.get("role_aliases"), dict) else {}
        suspicious = review.get("suspicious_roles") if isinstance(review.get("suspicious_roles"), list) else []
        role_lines = "\n".join(f"- {role}" for role in roles[:28]) or "未获取到稳定角色名候选；重要人物不得编造姓名，无法确认时只用明确身份。"
        alias_lines = "\n".join(f"- [{wrong}] -> [{right}]" for wrong, right in list(aliases.items())[:18]) or "无"
        suspicious_lines = []
        for item in suspicious[:18]:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip()
            reason = str(item.get("reason") or "").strip()
            suggest = str(item.get("suggest") or "").strip()
            if role:
                suspicious_lines.append(f"- [{role}]：{reason or '需要复核'}{('；建议：[' + suggest + ']') if suggest else ''}")
        snippet_lines = []
        for item in role_context.get("snippets", [])[:3]:
            snippet_lines.append(f"来源：{item.get('source', '')}\n{item.get('text', '')[:420]}")
        confidence = review.get("confidence")
        try:
            confidence_text = f"{float(confidence):.2f}"
        except (TypeError, ValueError):
            confidence_text = "--"
        return f"""[写作前角色证据]
片名/文件线索：{review.get("title") or role_context.get("title") or "未填写"}
审查置信度：{confidence_text}
资料依据：{review.get("source_summary") or "已结合识别结果整理角色候选。"}

可优先使用的真实角色名/明确身份：
{role_lines}

必须修正或避免的角色标记：
{alias_lines}

风险角色名：
{chr(10).join(suspicious_lines) if suspicious_lines else "无"}

        执行要求：
        - 本段只提供角色名、身份和对白归属证据，不新增或覆盖用户本次字数、比例、口吻、结构、开头、结尾和格式要求。
        - 开始写正文前，先在内部核对用户指令和识别结果中的 [角色名]，不得把错名带进文案。
        - 原片对白行只能使用上方真实角色名、对白证据表里的建议说话人/身份、明确身份或确认的发声物体。
        - 如果联网候选与对白证据表冲突，不能强行套真实人名；必须优先保留证据表里的稳定身份，除非能确认该身份对应真实角色。
        - 如果置信度不足，不要编造新名字，改用明确身份；不要把台词开头被称呼的人当成说话人。

        联网资料摘录：
        {chr(10).join(snippet_lines) if snippet_lines else "无"}"""
