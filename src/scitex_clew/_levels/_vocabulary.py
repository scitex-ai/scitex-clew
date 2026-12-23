#!/usr/bin/env python3
"""Verification levels and honest verdicts: names, costs and labels.

THE LEVELS (how hard a claim was checked)
-----------------------------------------
``1 link``     the claim's source still hashes to the recorded bytes and its
               recorded lineage holds (``clew verify``). Milliseconds.
``2 value``    level 1, and the stated value was re-read from the source and
               matched (a claim registered with ``source_keys``). Cheap.
``3 rerun``    the computation behind the source was re-executed in a
               sandbox and reproduced the recorded outputs (``rerun_dag``).
               Costly: as slow as the pipeline. Premium.
``4 rebuild``  re-executed from scratch in an isolated environment rebuilt
               from the record (a container). Premium; reported
               ``unavailable`` until a rebuild runner is configured.

These extend the older :class:`scitex_clew._chain._types.VerificationLevel`
(``CACHE`` = level 1, ``RERUN`` = level 3; its ``REGISTERED`` is a
timestamp attestation, :func:`scitex_clew.stamp`, orthogonal to depth).

THE VERDICTS (what the check can honestly say)
----------------------------------------------
``verified``      proven at the level reached (``achieved_level`` >= 1).
``unverifiable``  the link cannot be proven: the source changed or is
                  missing, no computation was recorded, nothing is linked.
                  This does NOT say the result is wrong -- only that clew
                  cannot show where it came from any more.
``contradicted``  a re-read value (level 2) or a re-run (level 3+) gave a
                  different result than the one stated or recorded.
"""

from __future__ import annotations

__all__ = [
    "CONTRADICTED",
    "LEVELS",
    "OUTCOME_VERDICTS",
    "UNVERIFIABLE",
    "VERDICTS",
    "VERIFIED",
    "label",
]

VERIFIED = "verified"
UNVERIFIABLE = "unverifiable"
CONTRADICTED = "contradicted"
VERDICTS = (VERIFIED, UNVERIFIABLE, CONTRADICTED)

#: level -> its key, the name a reader sees, what it proves, its cost and
#: whether it is a premium check.
LEVELS: dict[int, dict] = {
    1: {
        "name": "link",
        "title_en": "Record match",
        "title_ja": "記録一致",
        "en": "hash/link check",
        "ja": "つながりの確認（ハッシュ照合）",
        "cost": "cheap",
        "premium": False,
    },
    2: {
        "name": "value",
        "title_en": "Source match",
        "title_ja": "元資料一致",
        "en": "value re-read from the source",
        "ja": "元資料から値を再読み取り",
        "cost": "cheap",
        "premium": False,
    },
    3: {
        "name": "rerun",
        "title_en": "Re-run match",
        "title_ja": "再計算一致",
        "en": "computation re-run",
        "ja": "計算の再実行",
        "cost": "costly",
        "premium": True,
    },
    4: {
        "name": "rebuild",
        "title_en": "Clean-room match",
        "title_ja": "隔離環境一致",
        "en": "rebuilt in an isolated environment",
        "ja": "隔離環境で再構築して再実行",
        "cost": "costly",
        "premium": True,
    },
}

#: clew claim outcome -> (verdict, level the outcome was decided at,
#: reason in English, reason in Japanese). The reasons complete the labels
#: of :func:`label`, so they name what happened, never "broken".
OUTCOME_VERDICTS: dict[str, tuple[str, int, str, str]] = {
    "OK": (VERIFIED, 1, "the link to the recorded source holds", "元資料とのつながりを確認"),
    "VALUE_UNCHECKED": (
        VERIFIED,
        1,
        "the link holds; the value itself was not re-read",
        "つながりを確認（値そのものは未照合）",
    ),
    "EXCEPTION": (
        VERIFIED,
        1,
        "the link holds through a step declared by hand",
        "つながりを確認（手作業で申告された工程を含む）",
    ),
    "VALUE_MISMATCH": (
        CONTRADICTED,
        2,
        "the value in the source differs from the stated value",
        "元資料の値が記載と異なる",
    ),
    "HASH_MISMATCH": (
        UNVERIFIABLE,
        0,
        "the source changed after the claim was registered",
        "元資料が変わった",
    ),
    "SOURCE_MISSING": (UNVERIFIABLE, 0, "the source file is missing", "元資料が見つからない"),
    "STALE_LINEAGE": (
        UNVERIFIABLE,
        0,
        "an input, script or run changed after the computation",
        "計算の元になった資料や手順が変わった",
    ),
    "NO_LINEAGE": (
        UNVERIFIABLE,
        0,
        "no computation is recorded behind the source",
        "計算の記録がない",
    ),
    "UNVERIFIED": (UNVERIFIABLE, 0, "no source is linked to the claim", "根拠となる資料が登録されていない"),
    "UNSUPPORTED": (
        UNVERIFIABLE,
        0,
        "the claim rests on no evidence claim",
        "根拠となる主張が登録されていない",
    ),
    "EXTERNAL_MISSING": (
        UNVERIFIABLE,
        0,
        "an input from outside the project is absent here",
        "プロジェクト外の入力がここにない",
    ),
    "ENV_NOT_REPRODUCIBLE": (
        UNVERIFIABLE,
        0,
        "the recorded software environment cannot be reproduced",
        "計算環境を記録から再現できない",
    ),
    "CHILD_PROCESS_UNRECORDED": (
        UNVERIFIABLE,
        0,
        "a run started another program, and the files it read were not recorded",
        "計算の途中で起動した別のプログラムが読んだファイルの記録がない",
    ),
    "READ_UNRECORDED": (
        UNVERIFIABLE,
        0,
        "a run read a file that could not be recorded",
        "計算が読んだファイルの一部を記録できなかった",
    ),
    "UNSOURCED": (
        UNVERIFIABLE,
        0,
        "the lineage reaches no registered primary source",
        "登録された一次資料にたどり着かない",
    ),
    "SUPPORT_FAILED": (
        UNVERIFIABLE,
        0,
        "a claim it rests on cannot be proven",
        "支えとなる主張を確認できない",
    ),
    "SUPPORT_MISSING": (
        UNVERIFIABLE,
        0,
        "a claim it rests on is not registered",
        "支えとなる主張が登録されていない",
    ),
    "CLAIM_CYCLE": (
        UNVERIFIABLE,
        0,
        "the claims it rests on lead back to it",
        "主張の根拠が循環している",
    ),
    "VERIFY_ERROR": (
        UNVERIFIABLE,
        0,
        "the check could not complete",
        "確認処理を完了できなかった",
    ),
}

#: "OK" for a claim without a source of its own, such as a sentence: only what
#: it rests on was checked, and the reason must not sound like more.
SUPPORTS_ONLY = (
    "the claims it rests on were verified; the statement itself was not judged",
    "根拠となる数値などを確認（文章そのものは判定していません）",
)

#: A re-run that reproduced different outputs.
RERUN_CONTRADICTED = ("a re-run produced different outputs", "再実行で異なる結果が出た")


def label(verdict: str, level: int, reason_en: str, reason_ja: str) -> dict:
    """``{"en", "ja"}`` display labels for a verdict.

    ``verified`` names what agreed (``title_en`` / ``title_ja``), not the
    level's number.

    ``unverifiable`` says the link cannot be proven -- and that the result
    may still be right; it never calls the result wrong or "broken".
    """
    if verdict == VERIFIED:
        lv = LEVELS[level]
        return {
            "en": f"{lv['title_en']}: {reason_en}",
            "ja": f"{lv['title_ja']}：{reason_ja}",
        }
    if verdict == CONTRADICTED:
        return {
            "en": f"Result does not match ({reason_en})",
            "ja": f"結果が一致しません（{reason_ja}）",
        }
    return {
        "en": f"Link cannot be proven ({reason_en}); the result may still be right",
        "ja": f"つながりを確認できません（{reason_ja}）。結果が誤りとは限りません",
    }


# EOF
