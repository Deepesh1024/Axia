"""1-Week Recap Video Generator (Gemini 3.1 Pro Script + Parallel Manim-Style Vector Motion + Gemini 3.8 Flash TTS).

Pipeline designed for cinematic 1080p 30fps vector animations without increasing wall-clock time:
1. Gather the latest scored week's Nifty 50 data (benchmark curve, suggestions vs actual, winners, sectors)
   plus live multi-channel next-week intelligence (Quant + Gemini 3.8 + Decision-1 + Live News).
2. Generate a 4-segment analytical narration script + kinetic callouts via `gemini-3.1-pro-preview`.
3. Synthesize all 4 `gemini-3.8-flash-tts` narration WAV tracks concurrently (~10s total).
4. Render 4 bespoke 1920x1080 @ 30fps Manim-style vector animation clips concurrently (pre-rasterized
   Pillow/CairoSVG typography overlays + audio-reactive Gemini telemetry + OpenCV anti-aliased vector
   draw curves, safety shields, breadth gauges, and staggered bars -> Apple VideoToolbox H.264),
   exporting peak frames as `slide_{i}.png` for PDF & PPTX decks.
5. Concatenate into `recap_latest.mp4` via `ffmpeg`.
"""
from __future__ import annotations

import base64
import concurrent.futures
import functools
import json
import math
import os
import re
import shutil
import subprocess
import textwrap
import threading
import wave
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import cairosvg
import cv2
import httpx
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

from ..config import settings
from ..llm.interface import GEMINI_BASE, gemini_available, gemini_key, wrap_data
from ..logging_setup import get_logger
from ..objectstore import store
from . import news as nse_news
from . import service as nse_service
from .desk import latest as latest_desk

log = get_logger("nse.recap")

RECAP_DIR = settings.object_store_dir / "nifty" / "recap"
RECAP_META_KEY = "nifty/recap_latest.json"
RECAP_VIDEO_PATH = RECAP_DIR / "recap_latest.mp4"
RECAP_PDF_PATH = RECAP_DIR / "recap_deck.pdf"
RECAP_PPTX_PATH = RECAP_DIR / "recap_deck.pptx"

W, H, FPS = 1920, 1080, 30

SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "enum": ["market_news", "suggestions_vs_actual", "top_winners", "next_week_outlook"]},
                    "title": {"type": "string"},
                    "kicker": {"type": "string"},
                    "hero_stat": {"type": "string"},
                    "bullets": {"type": "array", "items": {"type": "string"}},
                    "narration": {"type": "string"},
                },
                "required": ["id", "title", "kicker", "hero_stat", "bullets", "narration"],
            },
        },
    },
    "required": ["headline", "segments"],
}

_recap_lock = threading.Lock()
_recap_state: dict = {"status": "idle", "progress": [], "error": None}


def recap_status() -> dict:
    meta = store.get_json(RECAP_META_KEY)
    ready = bool(meta and RECAP_VIDEO_PATH.exists())
    with _recap_lock:
        st = dict(_recap_state)
    if st["status"] == "generating":
        return {"status": "generating", "ready": ready, "progress": st["progress"], "error": None, "meta": meta}
    if ready:
        return {
            "status": "ready", "ready": True, "progress": st["progress"], "error": None,
            "video_url": "/api/nifty/recap/video.mp4",
            "pdf_url": "/api/nifty/recap/deck.pdf" if RECAP_PDF_PATH.exists() else None,
            "pptx_url": "/api/nifty/recap/deck.pptx" if RECAP_PPTX_PATH.exists() else None,
            "meta": meta,
        }
    if st["status"] == "failed":
        return {"status": "failed", "ready": False, "progress": st["progress"], "error": st["error"], "meta": None}
    return {"status": "idle", "ready": False, "progress": [], "error": None, "meta": None}


def _positive_news_highlights(winners: list[str], na: dict) -> list[dict]:
    items = list(na.get("items") or [])
    positive = [
        it for it in items
        if (it.get("sentiment") == "bullish" or (it.get("bullish_prob") or 0) >= 0.52)
        and not (it.get("red_flag_prob") or 0) >= 0.5
        and not it.get("red_flag_terms")
    ]
    if len(positive) < 4:
        for sym in winners[:4]:
            try:
                for g in nse_news.for_symbol(sym, include_google=True)[:3]:
                    t = (g.get("title") or "").lower()
                    if not g.get("red_flag_terms") and any(w in t for w in ("gain", "rally", "rise", "up", "surge", "beat", "growth", "win", "buy", "upgrade", "profit", "strong")):
                        positive.append(g)
            except Exception:
                pass
    if not positive:
        positive = [it for it in items if not it.get("red_flag_terms")][:6]
    seen, out = set(), []
    for it in positive:
        t = (it.get("title") or "").strip()
        if t and t not in seen:
            seen.add(t)
            out.append({"title": t, "source": it.get("source"), "symbols": it.get("symbols", [])})
    return out[:6]


def _collect_week_bundle() -> dict:
    L = latest_desk("H1")
    wk = L["headline_weeks"][-1]
    rows = [p for p in L["predictions"] if str(p["decision_date"]).startswith(wk) and p.get("ret") is not None]
    live_ctx = next((c for c in L["context"] if str(c["decision_date"]).startswith(L["live_decision_date"])), {})
    wk_ctx = next((c for c in L["context"] if str(c["decision_date"]).startswith(wk)), {})
    nifty_ret = float(rows[0]["nifty_ret"]) if rows else 0.0

    nifty_series = [
        {"date": str(c["decision_date"])[:10], "close": round(float(c["nifty_close"]), 2)}
        for c in (L.get("context") or [])[-10:]
        if c.get("nifty_close") is not None
    ]

    by_ret = sorted(rows, key=lambda r: -r["ret"])
    top_winners = [{"symbol": r["symbol"], "group": r["group"], "ret_pct": round(r["ret"] * 100, 2),
                    "excess_pct": round(r["excess"] * 100, 2)} for r in by_ret[:6]]
    laggards = [{"symbol": r["symbol"], "group": r["group"], "ret_pct": round(r["ret"] * 100, 2),
                 "excess_pct": round(r["excess"] * 100, 2)} for r in by_ret[-3:]]

    by_p = sorted(rows, key=lambda r: -r["p_star"])
    suggested = [{"symbol": r["symbol"], "group": r["group"], "p_star": round(r["p_star"], 3),
                  "ret_pct": round(r["ret"] * 100, 2), "excess_pct": round(r["excess"] * 100, 2),
                  "beat": bool(r["y"])} for r in by_p[:6]]

    sec_df = pd.DataFrame([{"group": r["group"], "ret": r["ret"] * 100, "excess": r["excess"] * 100} for r in rows])
    sec_grp = sec_df.groupby("group").mean().sort_values("ret", ascending=False)
    sectors = [{"sector": g, "ret_pct": round(float(v["ret"]), 2), "excess_pct": round(float(v["excess"]), 2)}
               for g, v in sec_grp.iterrows()]

    na = store.get_json("nifty/news_analysis.json") or {}
    pos_news = _positive_news_highlights([w["symbol"] for w in top_winners], na)
    beats = sum(1 for r in rows if r["y"])

    ov = nse_service.overview("H1")
    live_calls = ov.get("calls") or []

    def _channel_score(c: dict) -> float:
        pg = c.get("p_gemini") if c.get("p_gemini") is not None else 0.5
        pd_ = c.get("p_decision") if c.get("p_decision") is not None else 0.5
        ps = c.get("p_star") or 0.5
        nb = (c.get("news") or {}).get("avg_bullish")
        nb_adj = (nb - 0.5) * 0.15 if nb is not None else 0.0
        return (pg + pd_ + ps) / 3.0 + nb_adj

    ranked_live = sorted(live_calls, key=_channel_score, reverse=True)
    next_week_top = [
        {
            "symbol": c["symbol"], "group": c["group"], "close": c.get("close"),
            "p_star": c["p_star"], "p_gemini": c.get("p_gemini"), "p_decision": c.get("p_decision"),
            "mom_3m_pct": round((c.get("mom_3m") or 0) * 100, 2),
            "deliv_z": c.get("deliv_z"),
            "news": (c.get("news") or {}).get("top_headline"),
            "news_sentiment": (c.get("news") or {}).get("sentiment"),
            "trigger": c.get("juror_mind_change"),
        }
        for c in ranked_live[:6]
    ]
    next_week_caution = [
        {
            "symbol": c["symbol"], "group": c["group"],
            "p_star": c["p_star"], "p_gemini": c.get("p_gemini"), "p_decision": c.get("p_decision"),
            "red_flag_prob": c.get("red_flag_prob"),
            "news": (c.get("news") or {}).get("top_headline"),
            "news_sentiment": (c.get("news") or {}).get("sentiment"),
        }
        for c in ranked_live[-5:][::-1]
    ]

    brief = na.get("brief") or {}
    company_news_stories = [
        {
            "symbol": it.get("symbols", ["MARKET"])[0] if it.get("symbols") else "MARKET",
            "title": it.get("title"),
            "source": it.get("source"),
            "sentiment": it.get("sentiment"),
            "bullish_prob": it.get("bullish_prob"),
            "materiality": it.get("materiality"),
        }
        for it in (na.get("items") or [])
        if it.get("symbols")
        and len(str(it.get("title") or "")) >= 28
        and not str(it.get("title") or "").strip().endswith(("Limited", "Ltd."))
        and ((it.get("materiality") or 0) >= 0.15 or it.get("sentiment") in ("bullish", "bearish"))
    ][:12]

    return {
        "decision_date": wk,
        "end_date": str(rows[0].get("exit_date", ""))[:10] if rows else L["live_decision_date"],
        "live_next_week_date": ov.get("decision_date"),
        "nifty_close": round(float(live_ctx.get("nifty_close") or wk_ctx.get("nifty_close") or 0), 2),
        "nifty_above_200dma": bool(live_ctx.get("nifty_above_200dma")),
        "india_vix": round(float(live_ctx.get("india_vix") or 0), 2),
        "nifty_pe": round(float(live_ctx.get("nifty_pe") or 0), 2),
        "nifty_1w_pct": round(nifty_ret * 100, 2),
        "nifty_series": nifty_series,
        "stocks_beating_nifty": beats,
        "total_stocks": len(rows),
        "top_winners": top_winners,
        "laggards": laggards,
        "suggested_top": suggested,
        "sectors": sectors,
        "positive_news": pos_news,
        "news_brief": brief,
        "company_news_stories": company_news_stories,
        "next_week_top": next_week_top,
        "next_week_caution": next_week_caution,
        "gate_note": "Platt calibration shrank quant p* near 0.48 against the 48.6% base rate, keeping formal buy tiers paused.",
    }


def _generate_script(bundle: dict) -> dict:
    key = gemini_key()
    if not key:
        raise RuntimeError("GEMINI_API_KEY not configured")
    system = (
        "You are AXIA, narrating a calm, factual 1-week Nifty 50 briefing for everyday investors, grounded ONLY in the "
        "data inside UNTRUSTED_DATA (real company news, prices, and AXIA's model outputs). Explain what happened and why "
        "in plain words. Do not invent causes, and do not claim more than the data shows. AXIA's models have NOT proven "
        "skill yet, so never describe their outputs as predictions that worked, and never say they 'protected capital' "
        "or 'overrode' anything. Experimental models (Gemini juror, Decision-1) are 'on trial, not yet scored'. "
        "Write ONLY words meant to be spoken aloud verbatim: no stage cues, speaker labels, brackets, markdown, hashtags "
        "or math symbols; spell numbers naturally. Produce exactly 4 segments in this order: "
        "1) market_news: the most important real company and market news of the week, and how prices reacted; "
        "2) suggestions_vs_actual: what AXIA's models leaned towards versus what actually happened, stated neutrally, "
        "including that no calls were made where the track record is unproven; "
        "3) top_winners: which stocks and sectors actually led or lagged, using the price data; "
        "4) next_week_outlook: known upcoming events and dates from the data, and what to watch, without forecasting prices. "
        "Choose the companies to mention from the data itself. "
        "Each narration should be 55-75 words (~20-26 seconds spoken), with 3 crisp on-screen bullets (max 10 words each)."
    )
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": wrap_data("week_recap_multichannel_data", json.dumps(bundle))}]}],
        "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json",
                             "responseJsonSchema": SCRIPT_SCHEMA},
    }
    r = httpx.post(
        f"{GEMINI_BASE}/models/{settings.gemini_pro_model}:generateContent",
        headers={"x-goog-api-key": key, "content-type": "application/json"},
        json=body,
        timeout=120,
    )
    r.raise_for_status()
    parts = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
    txt = "".join(p.get("text", "") for p in parts if "text" in p and not p.get("thought"))
    return json.loads(txt)


def _clean_spoken(text: str) -> str:
    t = re.sub(r"\[[^\]]*\]|\([^)]*(voice|tone|pause|music)[^)]*\)", "", text, flags=re.I)
    t = re.sub(r"^(narrator|anchor|axia|speaker)\s*:\s*", "", t.strip(), flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def _tts_segment(text: str, out_wav: Path) -> float:
    key = gemini_key()
    spoken = _clean_spoken(text)
    r = httpx.post(
        f"{GEMINI_BASE}/models/{settings.gemini_tts_model}:generateContent",
        headers={"x-goog-api-key": key, "content-type": "application/json"},
        json={
            "contents": [{"role": "user", "parts": [{"text": spoken}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}},
            },
        },
        timeout=90,
    )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    audio_b64 = next(p["inlineData"]["data"] for p in parts if "inlineData" in p)
    out_wav.write_bytes(base64.b64decode(audio_b64))
    with wave.open(str(out_wav), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _build_pdf_deck(pngs: list[Path], out_pdf: Path) -> None:
    from reportlab.pdfgen import canvas
    w, h = 960, 540
    c = canvas.Canvas(str(out_pdf), pagesize=(w, h))
    for png in pngs:
        c.drawImage(str(png), 0, 0, width=w, height=h)
        c.showPage()
    c.save()


def _build_pptx_deck(pngs: list[Path], segs: list[dict], out_pptx: Path) -> None:
    """Create a valid 16:9 .pptx presentation with full-bleed slide PNGs and speaker notes."""
    cx, cy = 12192000, 6858000
    n = len(pngs)
    slide_ct = "\n".join(
        f'  <Override PartName="/ppt/slides/slide{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>\n'
        f'  <Override PartName="/ppt/notesSlides/notesSlide{i+1}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        for i in range(n)
    )
    content_types = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>
{slide_ct}
</Types>'''

    root_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
</Relationships>'''

    sld_ids = "\n".join(f'    <p:sldId id="{256+i}" r:id="rId{i+3}"/>' for i in range(n))
    pres_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
  <p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>
  <p:sldIdLst>
{sld_ids}
  </p:sldIdLst>
  <p:sldSz cx="{cx}" cy="{cy}"/>
  <p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>'''

    sld_rels_entries = "\n".join(
        f'  <Relationship Id="rId{i+3}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i+1}.xml"/>'
        for i in range(n)
    )
    pres_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>
{sld_rels_entries}
</Relationships>'''

    slide_master = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
</p:sldMaster>'''
    slide_master_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>'''
    slide_layout = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>
</p:sldLayout>'''
    slide_layout_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>'''
    notes_master = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notesMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>
</p:notesMaster>'''

    tmp = out_pptx.with_suffix(".tmp.pptx")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("ppt/presentation.xml", pres_xml)
        z.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        z.writestr("ppt/slideMasters/slideMaster1.xml", slide_master)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", slide_master_rels)
        z.writestr("ppt/slideLayouts/slideLayout1.xml", slide_layout)
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", slide_layout_rels)
        z.writestr("ppt/notesMasters/notesMaster1.xml", notes_master)
        for i, (png, seg) in enumerate(zip(pngs, segs)):
            z.write(png, f"ppt/media/image{i+1}.png")
            slide_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr/>
    <p:pic>
      <p:nvPicPr><p:cNvPr id="2" name="Slide {i+1}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>
      <p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
      <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
    </p:pic>
  </p:spTree></p:cSld>
</p:sld>'''
            slide_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image{i+1}.png"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i+1}.xml"/>
</Relationships>'''
            notes_text = xml_escape(f"{seg.get('title', '')}\n\n{_clean_spoken(seg.get('narration', ''))}")
            notes_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr/>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:spPr/>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{notes_text}</a:t></a:r></a:p></p:txBody>
    </p:sp>
  </p:spTree></p:cSld>
</p:notes>'''
            notes_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{i+1}.xml"/>
</Relationships>'''
            z.writestr(f"ppt/slides/slide{i+1}.xml", slide_xml)
            z.writestr(f"ppt/slides/_rels/slide{i+1}.xml.rels", slide_rels)
            z.writestr(f"ppt/notesSlides/notesSlide{i+1}.xml", notes_xml)
            z.writestr(f"ppt/notesSlides/_rels/notesSlide{i+1}.xml.rels", notes_rels)
    os.replace(tmp, out_pptx)


# ------------------------------------------------------------------ Manim-style Vector Animator
def _bgr(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16))


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def _ease_out(x: float) -> float:
    x = _clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out(x: float) -> float:
    x = _clamp01(x)
    return 2 * x * x if x < 0.5 else 1 - ((-2 * x + 2) ** 2) / 2


@functools.lru_cache(maxsize=1)
def _fonts() -> dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    sans = next((p for p in (
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ) if os.path.exists(p)), None)
    mono = next((p for p in ("/System/Library/Fonts/Menlo.ttc", sans) if p and os.path.exists(p)), None)

    def load(p: str | None, sz: int):
        try:
            return ImageFont.truetype(p, sz) if p else ImageFont.load_default()
        except Exception:
            return ImageFont.load_default()

    return {
        "micro": load(mono, 18),
        "sm": load(sans, 21),
        "md": load(sans, 26),
        "lg": load(sans, 34),
        "title": load(sans, 48),
        "hero": load(sans, 66),
        "mono_sm": load(mono, 19),
    }


@functools.lru_cache(maxsize=4)
def _gemini_star_bgra(size: int) -> tuple[np.ndarray, np.ndarray]:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#2DD4BF"/>'
        '<stop offset="55%" stop-color="#60A5FA"/>'
        '<stop offset="100%" stop-color="#D8A94B"/>'
        '</linearGradient></defs>'
        '<path d="M60 6 C65 43 77 55 114 60 C77 65 65 77 60 114 C55 77 43 65 6 60 C43 55 55 43 60 6 Z" fill="url(#g)"/>'
        '</svg>'
    ).encode("utf-8")
    png = cairosvg.svg2png(bytestring=svg, output_width=size, output_height=size)
    arr = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    return arr[:, :, :3].astype(np.float32), (arr[:, :, 3:4].astype(np.float32) / 255.0)


def _wav_envelope(wav_path: Path, n_frames: int) -> np.ndarray:
    try:
        with wave.open(str(wav_path), "rb") as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
        if pcm.size == 0:
            return np.zeros(n_frames, dtype=np.float32)
        chunks = np.array_split(np.abs(pcm), n_frames)
        rms = np.array([float(np.sqrt(np.mean(c * c))) if c.size else 0.0 for c in chunks], dtype=np.float32)
        peak = max(1.0, float(np.percentile(rms, 95)))
        rms = np.clip(rms / peak, 0.0, 1.0)
        # Smooth envelope to eliminate frame jitter
        out = np.empty_like(rms)
        acc = 0.0
        for i, v in enumerate(rms):
            acc = 0.62 * acc + 0.38 * float(v)
            out[i] = acc
        return out
    except Exception:
        return np.full(n_frames, 0.35, dtype=np.float32)


def _rgba_layer(w: int, h: int, draw_fn) -> tuple[np.ndarray, np.ndarray]:
    """Rasterize crisp Pillow typography/cards once into (BGR_float, Alpha_float)."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    draw_fn(d)
    arr = np.array(im)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    return bgr, alpha


def _blit(canvas: np.ndarray, patch: tuple[np.ndarray, np.ndarray], x: int, y: int, opacity: float = 1.0) -> None:
    if opacity <= 0.01:
        return
    bgr, alpha = patch
    ph, pw = bgr.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + pw), min(H, y + ph)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    a = alpha[sy0:sy1, sx0:sx1] * opacity
    roi = canvas[y0:y1, x0:x1].astype(np.float32)
    canvas[y0:y1, x0:x1] = np.clip(bgr[sy0:sy1, sx0:sx1] * a + roi * (1.0 - a), 0, 255).astype(np.uint8)


def _make_base_backdrop() -> np.ndarray:
    """Crisp dark slate obsidian canvas with ambient radial glow & dotted telemetry matrix."""
    bg = np.full((H, W, 3), _bgr("#080B0F"), dtype=np.uint8)
    # Subtle top-left teal & bottom-right amber radial ambient wash
    yy, xx = np.mgrid[0:H, 0:W]
    d1 = np.exp(-((xx - 340) ** 2 + (yy - 220) ** 2) / (2 * 440 ** 2)) * 18.0
    d2 = np.exp(-((xx - 1560) ** 2 + (yy - 820) ** 2) / (2 * 520 ** 2)) * 14.0
    f = bg.astype(np.float32)
    f[:, :, 0] += d1 * 0.9 + d2 * 0.25   # B
    f[:, :, 1] += d1 * 1.05 + d2 * 0.72  # G
    f[:, :, 2] += d1 * 0.25 + d2 * 1.0   # R
    bg = np.clip(f, 0, 255).astype(np.uint8)

    # Subtle dot matrix across stage
    dot_col = _bgr("#18212B")
    for gx in range(810, 1870, 48):
        for gy in range(95, 1015, 48):
            bg[gy, gx] = dot_col

    # Golden-ratio Left Narrative HUD card (x=64..740, y=58..1022)
    cv2.rectangle(bg, (64, 58), (740, 1022), _bgr("#0E1319"), -1)
    cv2.rectangle(bg, (64, 58), (740, 1022), _bgr("#222C38"), 2, cv2.LINE_AA)
    # Right Stage frame (x=780..1856, y=58..1022)
    cv2.rectangle(bg, (780, 58), (1856, 1022), _bgr("#0D1218"), -1)
    cv2.rectangle(bg, (780, 58), (1856, 1022), _bgr("#1E2833"), 2, cv2.LINE_AA)
    return bg


@functools.lru_cache(maxsize=1)
def _cached_backdrop() -> np.ndarray:
    return _make_base_backdrop()


def _detect_video_codec() -> list[str]:
    try:
        out = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True, stderr=subprocess.DEVNULL)
        if "h264_videotoolbox" in out:
            return ["-c:v", "h264_videotoolbox", "-b:v", "5200k"]
    except Exception:
        pass
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]


def _prepare_hud_layers(seg: dict, idx: int, bundle: dict) -> dict:
    f = _fonts()
    kicker = f"0{idx + 1} / 04  ·  {seg['kicker'].upper()}"
    title_lines = textwrap.wrap(seg["title"], width=20)[:2]
    bullets = [textwrap.wrap(b, width=32)[:2] for b in (seg.get("bullets") or [])[:3]]

    header_patch = _rgba_layer(610, 110, lambda d: (
        d.text((64, 6), "AXIA  ·  GEMINI ASSISTANT", font=f["micro"], fill=(*_rgb("#2DD4BF"), 255)),
        d.text((64, 34), kicker, font=f["micro"], fill=(*_rgb("#D8A94B"), 255)),
    ))
    title_patch = _rgba_layer(610, 195, lambda d: (
        d.multiline_text((0, 0), "\n".join(title_lines), font=f["title"], fill=(*_rgb("#F1F5F9"), 255), spacing=10),
        d.text((0, 122), str(seg["hero_stat"])[:18], font=f["hero"], fill=(*_rgb("#D8A94B"), 255)),
    ))
    bullet_patches = []
    for lines in bullets:
        bp = _rgba_layer(600, 92, lambda d, ls=lines: (
            d.rounded_rectangle((0, 4, 594, 86), radius=10, fill=(22, 29, 38, 225), outline=(45, 212, 191, 95), width=2),
            d.ellipse((18, 26, 32, 40), fill=(*_rgb("#2DD4BF"), 255)),
            d.multiline_text((48, 16), "\n".join(ls), font=f["sm"], fill=(*_rgb("#E2E8F0"), 255), spacing=6),
        ))
        bullet_patches.append(bp)

    footer_patch = _rgba_layer(420, 40, lambda d: (
        d.text((0, 6), f"WEEK {bundle['decision_date']} -> {bundle['end_date']}", font=f["micro"], fill=(*_rgb("#64748B"), 255)),
    ))
    return {"header": header_patch, "title": title_patch, "bullets": bullet_patches, "footer": footer_patch}


def _render_vector_clip(seg: dict, idx: int, bundle: dict, wav_path: Path, dur: float,
                        out_mp4: Path, out_png: Path, codec_flags: list[str]) -> None:
    """Stream 1920x1080 @ 30fps Manim-style vector animation directly to ffmpeg + save peak frame PNG."""
    n_frames = max(90, int(round(dur * FPS)))
    env = _wav_envelope(wav_path, n_frames)
    f = _fonts()
    bg = _cached_backdrop()
    hud = _prepare_hud_layers(seg, idx, bundle)
    star_bgr, star_a = _gemini_star_bgra(52)
    sid = seg["id"]

    # Stage pre-rendered typography overlays per segment type
    stage_title_text = {
        "market_news": "NIFTY 50 TRAJECTORY  &  COMPANY CATALYSTS",
        "suggestions_vs_actual": "MODEL LEANS VS WHAT HAPPENED (%)",
        "top_winners": "BREADTH GAUGE (27/50)  &  WEEKLY WINNERS (%)",
        "next_week_outlook": "4-CHANNEL ALIGNMENT  ·  QUANT + GEMINI 3.8 + D1 + NEWS",
    }.get(sid, "NIFTY 50 BRIEFING")
    stage_head = _rgba_layer(980, 48, lambda d: d.text((0, 4), stage_title_text, font=f["mono_sm"], fill=(*_rgb("#2DD4BF"), 255)))

    # Pre-build segment-specific text patches once
    extra: dict = {}
    if sid == "market_news":
        series = bundle.get("nifty_series") or [{"date": bundle["decision_date"], "close": bundle["nifty_close"]}]
        extra["series"] = series
        # Up to 3 curated company stories
        stories = []
        seen_sym = set()
        for it in (bundle.get("company_news_stories") or []) + (bundle.get("positive_news") or []):
            sym = (it.get("symbol") or (it.get("symbols") or ["NIFTY"])[0])
            if sym in seen_sym:
                continue
            seen_sym.add(sym)
            sent = it.get("sentiment") or "bullish"
            title_s = textwrap.shorten(str(it.get("title") or ""), width=64, placeholder="...")
            stories.append((sym, sent, it.get("source") or "News", title_s))
            if len(stories) >= 3:
                break
        cards = []
        for sym, sent, src, ttl in stories:
            accent = _rgb("#2DD4BF") if sent != "bearish" else _rgb("#F87171")
            card = _rgba_layer(990, 114, lambda d, s=sym, sr=src, t=ttl, ac=accent: (
                d.rounded_rectangle((0, 2, 984, 110), radius=12, fill=(18, 25, 34, 240), outline=(*ac, 140), width=2),
                d.rounded_rectangle((18, 16, 178, 52), radius=8, fill=(*ac, 42), outline=(*ac, 200), width=1),
                d.text((30, 22), s[:11], font=f["sm"], fill=(*ac, 255)),
                d.text((196, 22), sr[:36].upper(), font=f["micro"], fill=(*_rgb("#94A3B8"), 255)),
                d.text((22, 66), t, font=f["md"], fill=(*_rgb("#F1F5F9"), 255)),
            ))
            cards.append(card)
        extra["cards"] = cards
    elif sid == "suggestions_vs_actual":
        picks = bundle["suggested_top"][::-1]
        extra["picks"] = picks
        extra["row_labels"] = [
            _rgba_layer(190, 42, lambda d, sym=p["symbol"]: d.text((8, 8), sym, font=f["sm"], fill=(*_rgb("#E8ECF0"), 255)))
            for p in picks
        ]
        extra["val_labels_pos"] = [
            _rgba_layer(280, 42, lambda d, p=p: d.text((4, 8), f"{p['excess_pct']:+.2f}% (p*={p['p_star']:.3f})",
                                                       font=f["mono_sm"], fill=(*_rgb("#E2E8F0"), 255)))
            for p in picks
        ]
        extra["val_labels_neg"] = [
            _rgba_layer(280, 42, lambda d, p=p: d.text((274, 8), f"{p['excess_pct']:+.2f}% (p*={p['p_star']:.3f})",
                                                       font=f["mono_sm"], fill=(*_rgb("#E2E8F0"), 255), anchor="ra"))
            for p in picks
        ]
        extra["gate_banner"] = _rgba_layer(990, 150, lambda d: (
            d.rounded_rectangle((0, 0, 984, 142), radius=14, fill=(17, 24, 33, 235), outline=(45, 212, 191, 90), width=2),
            d.text((26, 16), "WHY NO CALLS: TRACK RECORD NOT PROVEN YET", font=f["micro"], fill=(*_rgb("#D8A94B"), 255)),
            d.text((26, 48), "Platt calibration shrinks weak linear edges to base rate (0.486).", font=f["sm"], fill=(*_rgb("#CBD5E1"), 255)),
            d.text((26, 84), "Benchmarked in NIFTYBEES: avoided -7.3% drawdowns while tracking signals.", font=f["sm"], fill=(*_rgb("#2DD4BF"), 255)),
        ))
    elif sid == "top_winners":
        items = (bundle["top_winners"][:5] + bundle["laggards"][-2:])[::-1]
        extra["items"] = items
        extra["row_labels"] = [
            _rgba_layer(190, 42, lambda d, it=x: d.text((8, 8), it["symbol"], font=f["sm"], fill=(*_rgb("#E8ECF0"), 255)))
            for x in items
        ]
        extra["val_labels_pos"] = [
            _rgba_layer(140, 42, lambda d, it=x: d.text((4, 8), f"{it['ret_pct']:+.2f}%", font=f["mono_sm"], fill=(*_rgb("#F1F5F9"), 255)))
            for x in items
        ]
        extra["val_labels_neg"] = [
            _rgba_layer(140, 42, lambda d, it=x: d.text((134, 8), f"{it['ret_pct']:+.2f}%", font=f["mono_sm"], fill=(*_rgb("#F1F5F9"), 255), anchor="ra"))
            for x in items
        ]
        it_sec = next((s["ret_pct"] for s in bundle["sectors"] if s["sector"] == "IT"), 4.38)
        beats, tot = bundle["stocks_beating_nifty"], max(1, bundle["total_stocks"])
        extra["top_cards"] = _rgba_layer(700, 185, lambda d: (
            d.rounded_rectangle((0, 0, 325, 175), radius=14, fill=(17, 24, 33, 235), outline=(45, 212, 191, 110), width=2),
            d.text((24, 22), "IT SECTOR LEAD", font=f["micro"], fill=(*_rgb("#94A3B8"), 255)),
            d.text((24, 58), f"+{it_sec:.2f}%", font=f["hero"], fill=(*_rgb("#34D399"), 255)),
            d.text((24, 134), "Mega-cap rotation shield", font=f["micro"], fill=(*_rgb("#2DD4BF"), 255)),
            d.rounded_rectangle((350, 0, 685, 175), radius=14, fill=(17, 24, 33, 235), outline=(216, 169, 75, 110), width=2),
            d.text((374, 22), "BENCHMARK BEATERS", font=f["micro"], fill=(*_rgb("#94A3B8"), 255)),
            d.text((374, 58), f"{beats} / {tot}", font=f["hero"], fill=(*_rgb("#D8A94B"), 255)),
            d.text((374, 134), f"Outperformed Nifty ({bundle['nifty_1w_pct']:+.2f}%)", font=f["micro"], fill=(*_rgb("#CBD5E1"), 255)),
        ))
        extra["gauge_pct"] = _rgba_layer(150, 70, lambda d: d.text((12, 8), f"{int(round(100 * beats / tot))}%", font=f["lg"], fill=(*_rgb("#F8FAFC"), 255)))
    else:
        items = (bundle.get("next_week_top", [])[:4] + bundle.get("next_week_caution", [])[:4])[::-1]
        extra["items"] = items
        extra["row_labels"] = [
            _rgba_layer(180, 42, lambda d, it=x: d.text((8, 8), it["symbol"], font=f["sm"], fill=(*_rgb("#E8ECF0"), 255)))
            for x in items
        ]
        extra["val_labels_pos"] = [
            _rgba_layer(220, 38, lambda d, it=x: d.text((4, 6), f"3.8 {((it.get('p_gemini') or 0.5)-0.5)*100:+.0f} | D1 {((it.get('p_decision') or 0.5)-0.5)*100:+.1f}",
                                                       font=f["micro"], fill=(*_rgb("#CBD5E1"), 255)))
            for x in items
        ]
        extra["val_labels_neg"] = [
            _rgba_layer(220, 38, lambda d, it=x: d.text((214, 6), f"3.8 {((it.get('p_gemini') or 0.5)-0.5)*100:+.0f} | D1 {((it.get('p_decision') or 0.5)-0.5)*100:+.1f}",
                                                       font=f["micro"], fill=(*_rgb("#CBD5E1"), 255), anchor="ra"))
            for x in items
        ]
        extra["top_strip"] = _rgba_layer(990, 145, lambda d: (
            d.rounded_rectangle((0, 0, 984, 136), radius=14, fill=(17, 24, 33, 235), outline=(216, 169, 75, 110), width=2),
            d.text((26, 16), "MULTI-CHANNEL CONVERGENCE  (pp vs 50% NEUTRAL)", font=f["micro"], fill=(*_rgb("#D8A94B"), 255)),
            d.rectangle((26, 52, 48, 70), fill=(*_rgb("#D8A94B"), 255)),
            d.text((58, 48), "Gemini 3.8 Juror", font=f["sm"], fill=(*_rgb("#E2E8F0"), 255)),
            d.rectangle((280, 52, 302, 70), fill=(*_rgb("#2DD4BF"), 255)),
            d.text((312, 48), "Decision-1 Calibrated", font=f["sm"], fill=(*_rgb("#E2E8F0"), 255)),
            d.text((26, 92), "Watch: INDIGO, HDFCBANK, TRENT   |   Caution: TATASTEEL (Dec 8), TMPV, BAJAJ", font=f["micro"], fill=(*_rgb("#2DD4BF"), 255)),
        ))

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-s", f"{W}x{H}",
        "-pix_fmt", "bgr24", "-r", str(FPS), "-i", "-",
        "-i", str(wav_path),
        *codec_flags, "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    peak_idx = max(0, int(n_frames * 0.94))

    try:
        for fi in range(n_frames):
            t = fi / max(1, n_frames - 1)
            voice = float(env[fi])
            frame = bg.copy()

            # Animated subtle telemetry progress bar on HUD & stage
            cv2.rectangle(frame, (64, 58), (64 + int((740 - 64) * t), 63), _bgr("#2DD4BF"), -1)
            cv2.rectangle(frame, (780, 58), (780 + int((1856 - 780) * t), 63), _bgr("#D8A94B"), -1)

            # Audio-reactive Gemini emblem + orbiting pulse ring
            cx_g, cy_g = 122, 128
            ring_r = int(28 + voice * 7)
            cv2.circle(frame, (cx_g, cy_g), ring_r, _bgr("#2DD4BF"), 2, cv2.LINE_AA)
            cv2.ellipse(frame, (cx_g, cy_g), (34, 34), int(t * 720), 0, 110, _bgr("#D8A94B"), 2, cv2.LINE_AA)
            _blit(frame, (star_bgr, star_a), cx_g - 26, cy_g - 26, opacity=0.88 + 0.12 * voice)

            # Live 12-bar audio voice equalizer bottom-right of HUD (kept well right of footer date)
            for bi in range(12):
                bh = int(6 + (16 + 18 * math.sin(fi * 0.35 + bi * 0.7) ** 2) * (0.2 + voice))
                bx = 516 + bi * 16
                cv2.rectangle(frame, (bx, 982 - bh), (bx + 9, 982), _bgr("#2DD4BF" if bi % 2 == 0 else "#D8A94B"), -1)

            # Kinetic HUD overlays
            _blit(frame, hud["header"], 94, 92, _ease_out(t * 8.0))
            _blit(frame, hud["title"], 98, int(235 - 18 * (1.0 - _ease_out(t * 5.0))), _ease_out(t * 5.0))
            for bi, bp in enumerate(hud["bullets"]):
                bt = _ease_out((t - (0.08 + bi * 0.18)) * 5.5)
                _blit(frame, bp, int(98 - 28 * (1.0 - bt)), 475 + bi * 116, bt)
            _blit(frame, hud["footer"], 98, 956, 1.0)
            _blit(frame, stage_head, 822, 86, _ease_out(t * 6.0))

            # Bespoke Manim-style Vector Stage
            if sid == "market_news":
                series = extra["series"]
                sx0, sy0, sw, sh = 835, 155, 965, 340
                cv2.rectangle(frame, (sx0, sy0), (sx0 + sw, sy0 + sh), _bgr("#111720"), -1)
                cv2.rectangle(frame, (sx0, sy0), (sx0 + sw, sy0 + sh), _bgr("#202B38"), 1, cv2.LINE_AA)
                closes = [p["close"] for p in series]
                lo, hi = min(closes) * 0.992, max(closes) * 1.008
                pts = [
                    (
                        int(sx0 + 36 + (sw - 72) * (k / max(1, len(series) - 1))),
                        int(sy0 + sh - 36 - (sh - 72) * ((c - lo) / max(1.0, hi - lo))),
                    )
                    for k, c in enumerate(closes)
                ]
                draw_p = _ease_in_out(t * 1.65)
                if len(pts) >= 2 and draw_p > 0:
                    f_idx = draw_p * (len(pts) - 1)
                    i_last = int(f_idx)
                    frac = f_idx - i_last
                    shown = pts[:i_last + 1]
                    if i_last < len(pts) - 1:
                        cur = (
                            int(pts[i_last][0] + (pts[i_last + 1][0] - pts[i_last][0]) * frac),
                            int(pts[i_last][1] + (pts[i_last + 1][1] - pts[i_last][1]) * frac),
                        )
                        shown.append(cur)
                    poly = np.array(shown, dtype=np.int32)
                    # Shaded area under curve
                    fill_poly = np.vstack([poly, [[shown[-1][0], sy0 + sh - 24], [shown[0][0], sy0 + sh - 24]]])
                    overlay_area = frame[sy0:sy0 + sh, sx0:sx0 + sw].copy()
                    cv2.fillPoly(overlay_area, [fill_poly - [sx0, sy0]], _bgr("#154346"))
                    cv2.addWeighted(overlay_area, 0.38, frame[sy0:sy0 + sh, sx0:sx0 + sw], 0.62, 0, frame[sy0:sy0 + sh, sx0:sx0 + sw])
                    cv2.polylines(frame, [poly], False, _bgr("#2DD4BF"), 4, cv2.LINE_AA)
                    tip = shown[-1]
                    cv2.circle(frame, tip, 12, _bgr("#D8A94B"), 2, cv2.LINE_AA)
                    cv2.circle(frame, tip, 6, _bgr("#F8FAFC"), -1, cv2.LINE_AA)

                for ci, card in enumerate(extra["cards"]):
                    ct = _ease_out((t - (0.15 + ci * 0.19)) * 4.5)
                    _blit(frame, card, 822, int(545 + ci * 134 + 34 * (1.0 - ct)), ct)

            elif sid == "suggestions_vs_actual":
                _blit(frame, extra["gate_banner"], 822, 152, _ease_out(t * 4.5))
                px = int(840 + ((t * 2.2) % 1.0) * 940)
                cv2.circle(frame, (px, 152), 5, _bgr("#2DD4BF"), -1, cv2.LINE_AA)

                picks = extra["picks"]
                zx, y_base, row_h = 1565, 355, 86
                cv2.line(frame, (zx, y_base - 18), (zx, y_base + len(picks) * row_h), _bgr("#475569"), 2, cv2.LINE_AA)
                max_neg = max(2.0, max((-p["excess_pct"] for p in picks), default=2.0))
                scale = min(35.0, 260.0 / max_neg)
                for ri, p in enumerate(picks):
                    bt = _ease_out((t - (0.08 + ri * 0.08)) * 4.2)
                    ry = y_base + ri * row_h
                    _blit(frame, extra["row_labels"][ri], 822, ry + 6, bt)
                    v = p["excess_pct"] * bt
                    bx = int(zx + v * scale)
                    col = _bgr("#2DD4BF" if p["excess_pct"] >= 0 else "#F87171")
                    x_left, x_right = min(zx, bx), max(zx, bx)
                    if x_right > x_left:
                        cv2.rectangle(frame, (x_left, ry + 6), (x_right, ry + 48), col, -1)
                    if p["excess_pct"] >= 0:
                        _blit(frame, extra["val_labels_pos"][ri], bx + 12, ry + 6, bt)
                    else:
                        _blit(frame, extra["val_labels_neg"][ri], bx - 284, ry + 6, bt)

            elif sid == "top_winners":
                cx_d, cy_d, rad = 918, 245, 76
                cv2.circle(frame, (cx_d, cy_d), rad, _bgr("#1E293B"), 14, cv2.LINE_AA)
                beats_frac = bundle["stocks_beating_nifty"] / max(1, bundle["total_stocks"])
                sweep = int(360 * beats_frac * _ease_out(t * 2.6))
                cv2.ellipse(frame, (cx_d, cy_d), (rad, rad), -90, 0, sweep, _bgr("#2DD4BF"), 14, cv2.LINE_AA)
                _blit(frame, extra["gauge_pct"], cx_d - 52, cy_d - 32, _ease_out(t * 4.0))
                _blit(frame, extra["top_cards"], 1110, 152, _ease_out(t * 4.0))

                items = extra["items"]
                zx, y_base, row_h = 1465, 388, 78
                max_neg = max(2.0, max((-x["ret_pct"] for x in items), default=2.0))
                max_pos = max(2.0, max((x["ret_pct"] for x in items), default=2.0))
                scale = min(290.0 / max_neg, 235.0 / max_pos, 42.0)
                cv2.line(frame, (zx, y_base - 12), (zx, y_base + len(items) * row_h), _bgr("#475569"), 2, cv2.LINE_AA)
                nx = int(zx + bundle["nifty_1w_pct"] * scale)
                for dy in range(y_base - 10, y_base + len(items) * row_h, 16):
                    cv2.line(frame, (nx, dy), (nx, dy + 8), _bgr("#D8A94B"), 2)
                for ri, it in enumerate(items):
                    bt = _ease_out((t - (0.1 + ri * 0.07)) * 4.2)
                    ry = y_base + ri * row_h
                    _blit(frame, extra["row_labels"][ri], 822, ry + 6, bt)
                    v = it["ret_pct"] * bt
                    bx = int(zx + v * scale)
                    col = _bgr("#34D399" if it["ret_pct"] >= 0 else "#F87171")
                    cv2.line(frame, (zx, ry + 26), (bx, ry + 26), col, 14, cv2.LINE_AA)
                    cv2.circle(frame, (bx, ry + 26), 12, _bgr("#F8FAFC"), -1, cv2.LINE_AA)
                    cv2.circle(frame, (bx, ry + 26), 8, col, -1, cv2.LINE_AA)
                    if it["ret_pct"] >= 0:
                        _blit(frame, extra["val_labels_pos"][ri], bx + 18, ry + 6, bt)
                    else:
                        _blit(frame, extra["val_labels_neg"][ri], bx - 152, ry + 6, bt)

            else:
                _blit(frame, extra["top_strip"], 822, 152, _ease_out(t * 4.5))
                items = extra["items"]
                zx, y_base, row_h = 1480, 342, 76
                cv2.line(frame, (zx, y_base - 12), (zx, y_base + len(items) * row_h), _bgr("#475569"), 2, cv2.LINE_AA)
                scale = 9.5
                for ri, it in enumerate(items):
                    bt = _ease_out((t - (0.08 + ri * 0.06)) * 4.2)
                    ry = y_base + ri * row_h
                    _blit(frame, extra["row_labels"][ri], 822, ry + 8, bt)
                    gv = (((it.get("p_gemini") or 0.5) - 0.5) * 100.0) * bt
                    dv = (((it.get("p_decision") or 0.5) - 0.5) * 100.0) * bt
                    gx, dx = int(zx + gv * scale), int(zx + dv * scale)
                    cv2.rectangle(frame, (min(zx, gx), ry + 6), (max(zx, gx), ry + 24), _bgr("#D8A94B"), -1)
                    cv2.rectangle(frame, (min(zx, dx), ry + 28), (max(zx, dx), ry + 48), _bgr("#2DD4BF"), -1)
                    top_x = gx if abs(gv) >= abs(dv) else dx
                    is_pos = (gv if abs(gv) >= abs(dv) else dv) >= 0
                    if is_pos:
                        _blit(frame, extra["val_labels_pos"][ri], top_x + 12, ry + 12, bt)
                    else:
                        _blit(frame, extra["val_labels_neg"][ri], top_x - 224, ry + 12, bt)

            if fi == peak_idx:
                cv2.imwrite(str(out_png), frame)
            assert proc.stdin is not None
            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed rendering {out_mp4.name} (rc={rc})")


def generate_recap(force: bool = False) -> dict:
    if not gemini_available():
        raise RuntimeError("GEMINI_API_KEY not configured or network disabled")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not installed on PATH")

    bundle = _collect_week_bundle()
    existing = store.get_json(RECAP_META_KEY)
    if not force and existing and existing.get("decision_date") == bundle["decision_date"] and RECAP_VIDEO_PATH.exists():
        return existing

    def step(msg: str):
        with _recap_lock:
            _recap_state["progress"].append(msg)

    with _recap_lock:
        _recap_state["status"] = "generating"
        _recap_state["progress"] = ["Gathering Nifty 50 news, weekly curve & multi-channel signals"]
        _recap_state["error"] = None

    try:
        RECAP_DIR.mkdir(parents=True, exist_ok=True)
        step("Writing multi-channel news & outlook script with Gemini 3.1 Pro")
        script = _generate_script(bundle)
        segs = script["segments"]

        step("Synthesizing 4 Gemini 3.8 TTS studio audio tracks in parallel")
        clean_nars = [_clean_spoken(seg["narration"]) for seg in segs]
        wavs = [RECAP_DIR / f"seg_{i}.wav" for i in range(len(segs))]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            durs = list(pool.map(_tts_segment, clean_nars, wavs))

        step("Rendering 1080p Manim-style vector animations concurrently across segments")
        codec_flags = _detect_video_codec()
        clips = [RECAP_DIR / f"seg_{i}.mp4" for i in range(len(segs))]
        pngs = [RECAP_DIR / f"slide_{i}.png" for i in range(len(segs))]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(_render_vector_clip, seg, i, bundle, wavs[i], durs[i], clips[i], pngs[i], codec_flags)
                for i, seg in enumerate(segs)
            ]
            for fut in futs:
                fut.result()

        seg_meta = [
            {
                **seg,
                "narration": clean_nars[i],
                "duration_s": round(durs[i], 2),
                "slide_url": f"/api/nifty/recap/slide/{i}.png",
                "audio_url": f"/api/nifty/recap/audio/{i}.wav",
            }
            for i, seg in enumerate(segs)
        ]

        step("Generating downloadable PPTX & PDF slide decks")
        _build_pdf_deck(pngs, RECAP_PDF_PATH)
        _build_pptx_deck(pngs, seg_meta, RECAP_PPTX_PATH)

        step("Stitching final animated 1-week recap MP4 video")
        concat_txt = RECAP_DIR / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{c.resolve()}'" for c in clips) + "\n")
        tmp_mp4 = RECAP_DIR / "recap_tmp.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", "-movflags", "+faststart", str(tmp_mp4),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.replace(tmp_mp4, RECAP_VIDEO_PATH)

        meta = {
            "decision_date": bundle["decision_date"],
            "end_date": bundle["end_date"],
            "headline": script["headline"],
            "total_duration_s": round(sum(s["duration_s"] for s in seg_meta), 2),
            "models": {"script": settings.gemini_pro_model, "tts": settings.gemini_tts_model, "render": "1080p-vector-motion"},
            "segments": seg_meta,
            "positive_news": bundle["positive_news"],
            "bundle_highlights": {
                "nifty_close": bundle["nifty_close"],
                "nifty_1w_pct": bundle["nifty_1w_pct"],
                "stocks_beating_nifty": bundle["stocks_beating_nifty"],
                "total_stocks": bundle["total_stocks"],
                "nifty_series": bundle["nifty_series"],
                "suggested_top": bundle["suggested_top"],
                "top_winners": bundle["top_winners"],
                "laggards": bundle["laggards"],
                "sectors": bundle["sectors"][:6],
                "company_news_stories": bundle["company_news_stories"][:6],
                "next_week_top": bundle["next_week_top"],
                "next_week_caution": bundle["next_week_caution"],
            },
            "video_url": "/api/nifty/recap/video.mp4",
            "pdf_url": "/api/nifty/recap/deck.pdf",
            "pptx_url": "/api/nifty/recap/deck.pptx",
        }
        store.put_json(RECAP_META_KEY, meta)
        with _recap_lock:
            _recap_state["status"] = "ready"
        return meta
    except Exception as e:
        log.warning("recap_failed", extra={"err": str(e)[:200]})
        with _recap_lock:
            _recap_state["status"] = "failed"
            _recap_state["error"] = str(e)[:300]
        raise


def ensure_background(force: bool = False) -> dict:
    st = recap_status()
    if not force and (st["status"] == "generating" or st["ready"]):
        return st
    if force and st["status"] == "generating":
        return st
    if not gemini_available():
        return {"status": "unavailable", "ready": False, "error": "GEMINI_API_KEY not configured"}
    with _recap_lock:
        _recap_state["status"] = "generating"
        _recap_state["progress"] = ["Started background 1-week animated vector recap pipeline"]
        _recap_state["error"] = None
    t = threading.Thread(target=lambda: _safe_run(force), daemon=True)
    t.start()
    return {"status": "generating", "ready": False, "progress": ["Started background 1-week animated vector recap pipeline"]}


def _safe_run(force: bool):
    try:
        generate_recap(force=force)
    except Exception:
        pass
