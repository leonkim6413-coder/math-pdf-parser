"""
수식 이미지 → LaTeX 변환기
pix2tex(로컬) 우선 실행, 실패 또는 저신뢰 시 Mathpix API로 fallback

사용법:
  1. pix2tex만 사용:   python formula_ocr.py
  2. Mathpix만 사용:   python formula_ocr.py --engine mathpix
  3. 하이브리드(권장): python formula_ocr.py --engine hybrid

설치:
  pip install pix2tex[gui]          # pix2tex
  pip install requests pillow       # Mathpix API 클라이언트

Mathpix API Key 발급:
  https://mathpix.com → 가입 → API Keys → APP_ID / APP_KEY 복사
"""

import os
import sys
import json
import base64
import argparse
import time
from pathlib import Path
from PIL import Image

# ─── 설정 ────────────────────────────────────────────────────
CROP_DIR       = Path("formula_crops")          # 수식 PNG 폴더
PARSED_JSON    = Path("2023_3월_고3수학_통합파싱.json")   # 파싱 결과 JSON
OUTPUT_JSON    = Path("2023_3월_고3수학_with_latex.json") # 최종 출력

# Mathpix 인증 (환경변수 또는 직접 입력)
MATHPIX_APP_ID  = os.environ.get("MATHPIX_APP_ID",  "_ocr_0b2ed3_850acc")
MATHPIX_APP_KEY = os.environ.get("MATHPIX_APP_KEY", "7afe417ad31f0fc22816f2b3c9d355356505c9e9335e86fb782b3c525a00de32")

# pix2tex 신뢰 임계값 (이보다 낮으면 Mathpix로 재시도)
PIX2TEX_CONF_THRESHOLD = 0.7


# ─── pix2tex 엔진 ─────────────────────────────────────────────
class Pix2TexEngine:
    def __init__(self):
        self.model = None

    def load(self):
        if self.model is not None:
            return True
        try:
            from pix2tex.cli import LatexOCR
            print("[pix2tex] 모델 로딩 중... (첫 실행 시 시간이 걸립니다)")
            self.model = LatexOCR()
            print("[pix2tex] ✅ 모델 로딩 완료")
            return True
        except ImportError:
            print("[pix2tex] ❌ 설치 안 됨 → pip install pix2tex[gui]")
            return False
        except Exception as e:
            print(f"[pix2tex] ❌ 로딩 실패: {e}")
            return False

    def convert(self, img_path: Path) -> dict:
        if not self.load():
            return {'latex': None, 'confidence': 0.0, 'engine': 'pix2tex', 'error': 'not_installed'}
        try:
            img = Image.open(img_path).convert("RGB")
            latex = self.model(img)
            confidence = 1.0 if latex and len(latex.strip()) > 0 else 0.0
            return {'latex': latex, 'confidence': confidence, 'engine': 'pix2tex"}
        except Exception as e:
            return {'latex': None, 'confidence': 0.0, 'engine': 'pix2tex', 'error': str(e)}


class MathpixEngine:
    API_URL = "https://api.mathpix.com/v3/text"
    def convert(self, img_path: Path) -> dict:
        try:
            import requests
        except ImportError:
            return {'latex': None, 'confidence': 0.0, 'engine': 'mathpix', 'error': 'requests not installed'}
        with open(img_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        payload = {"src": f"data:image/png;base64,{b64}", "formats": ["latex_simplified"], "rm_spaces": True}
        headers = {"app_id": MATHPIX_APP_ID, "app_key": MATHPIX_APP_KEY, "Content-Type": "application/json"}
        try:
            resp = requests.post(self.API_URL, json=payload, headers=headers, timeout=15)
            data = resp.json()
            latex = data.get("latex_simplified", "")
            return {'latex': latex, 'confidence': data.get("confidence", 1.0), 'engine': 'mathpix'}
        except Exception as e:
            return {'latex': None, 'confidence': 0.0, 'engine': 'mathpix', 'error': str(e)}


class HybridEngine:
    def __init__(self):
        self.pix2tex = Pix2TexEngine()
        self.mathpix = MathpixEngine()
    def convert(self, img_path):
        result = self.pix2tex.convert(img_path)
        if result.get('latex') and result.get('confidence', 0) >= 0.7:
            return result
        return self.mathpix.convert(img_path)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=["pix2tex", "mathpix", "hybrid"], default="hybrid")
    args = parser.parse_args()
    print(f"Engine: {args.engine}")
