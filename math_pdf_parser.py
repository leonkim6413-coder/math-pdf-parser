"""
수학 문제집 PDF 파서 v2
- pdfplumber within_bbox 기반 2단 컬럼 분리
- 정규식으로 문제번호/배점/선택지 추출
- 과목 구분(공통/확률과통계/미적분/기하) 자동 감지
"""

import pdfplumber
import re
import json
from dataclasses import dataclass, asdict
from typing import List, Optional
from pathlib import Path


# ─── 패턴 ────────────────────────────────────────────────────
SECTION_PAT  = re.compile(r'[(（](확률과\s*통계|미적분|기하)[)）]')
PROB_SPLIT   = re.compile(r'(?m)(?=^\s*(\d{1,2})\.\s)', re.MULTILINE)
PROB_START   = re.compile(r'^\s*(\d{1,2})\.\s*(.*)$', re.DOTALL)
SCORE_PAT    = re.compile(r'\[(\d+)점\]')
CHOICE_CHARS = '①②③④⑤'
HEADER_PAT   = re.compile(
    r'(수학\s*영역|제\s*2\s*교시|전국연합|학력평가|문제지'
    r'|지\s*선\s*다\s*형|고\s*3|2023학년도)'
)


# ─── 데이터 클래스 ────────────────────────────────────────────
@dataclass
class ProblemItem:
    problem_no   : int
    score        : Optional[int]
    problem_type : str          # "5지선다" | "단답형"
    subject      : str          # 공통 | 확률과통계 | 미적분 | 기하
    page_start   : int
    body_text    : str          # 수식 포함 본문 (수식은 □로 치환)
    choice_text  : str          # ①②③④⑤ 보기
    raw_text     : str          # 원문 그대로
    has_formula  : bool         # 수식 영역 포함 여부


# ─── 여퍼 ────────────────────────────────────────────────────
def detect_subject(page_text: str) -> str:
    m = SECTION_PAT.search(page_text)
    if m:
        return m.group(1).replace(' ', '')
    return "공통"


def clean_header(text: str) -> str:
    """헤더/푸터 줄 제거"""
    lines = text.split('\n')
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if HEADER_PAT.search(stripped):
            continue
        # 단독 숫자(페이지번호) 무시: "1", "20", "9", "13" 등
        if re.match(r'^\d{1,2}$', stripped):
            continue
        cleaned.append(line)
    return '\n'.join(cleaned)


def split_choices(raw: str):
    """본문과 보기 분리"""
    body_lines, choice_lines = [], []
    for line in raw.split('\n'):
        if any(c in line for c in CHOICE_CHARS):
            choice_lines.append(line.strip())
        else:
            body_lines.append(line)
    body = '\n'.join(body_lines).strip()
    choices = ' '.join(choice_lines).strip()
    return body, choices


def has_formula_chars(text: str) -> bool:
    """수식/기호 문자 포함 여부 (HWP 수식은 빈 문자로 치환됨)"""
    # 깨진 수식은 짧은 단일문자나 공백이 많음
    non_ascii_count = sum(1 for c in text if ord(c) > 127 and c not in CHOICE_CHARS)
    return non_ascii_count > 0


def extract_problems_from_text(text: str, subject: str, page_no: int) -> List[dict]:
    """컬럼 텍스트에서 문제 목록 추출"""
    cleaned = clean_header(text)

    # 문제 번호로 분할
    segments = re.split(r'(?m)(?=^\s*\d{1,2}\.)', cleaned)
    problems = []

    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        m = re.match(r'^(\d{1,2})\.\s*(.*)', seg, re.DOTALL)
        if not m:
            continue

        no = int(m.group(1))
        content = m.group(2).strip()

        # 배점
        score_m = SCORE_PAT.search(content)
        score = int(score_m.group(1)) if score_m else None
        content_no_score = SCORE_PAT.sub('', content).strip()

        # 본문 / 선택지 분리
        body, choices = split_choices(content_no_score)

        # 문제 유형 판단 (23번 이상이고 보기가 없으면 단답형)
        prob_type = "단답형" if no >= 23 and not choices else "5지선다"

        problems.append({
            'no'      : no,
            'score'   : score,
            'body'    : body,
            'choices' : choices,
            'raw'     : seg,
            'subject' : subject,
            'page'    : page_no,
            'type'    : prob_type,
        })

    return problems


# ─── 메인 파서 ───────────────────────────────────────────────
def parse_math_pdf(pdf_path: str) -> List[ProblemItem]:
    results     : List[ProblemItem] = []
    seen_keys   : set               = set()   # (subject, no)

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)
        print(f"[INFO] 총 {total}페이지 파싱 시작\n")

        for page_idx, page in enumerate(pdf.pages):
            page_no   = page_idx + 1
            full_text = page.extract_text() or ''
            subject   = detect_subject(full_text)
            col_x     = page.width / 2

            # 2단 컬럼 각각 추출
            for is_right, bbox in enumerate([
                (0,     0, col_x,       page.height),
                (col_x, 0, page.width,  page.height),
            ]):
                col_page = page.within_bbox(bbox)
                col_text = col_page.extract_text() or ''
                if not col_text.strip():
                    continue

                probs = extract_problems_from_text(col_text, subject, page_no)

                for p in probs:
                    key = (p['subject'], p['no'])
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)

                    item = ProblemItem(
                        problem_no   = p['no'],
                        score        = p['score'],
                        problem_type = p['type'],
                        subject      = p['subject'],
                        page_start   = p['page'],
                        body_text    = p['body'],
                        choice_text  = p['choices'],
                        raw_text     = p['raw'],
                        has_formula  = has_formula_chars(p['body']),
                    )
                    results.append(item)
                    score_str = f"{p['score']}점" if p['score'] else "배점미상"
                    col_name  = "오른" if is_right else "왼"
                    print(f"  p{page_no} [{col_name}] [{p['subject']}] "
                          f"문제{p['no']:2d} ({score_str}) | "
                          f"{'수식포함' if item.has_formula else '텍스트'} | "
                          f"{p['type']}")

    return results


# ─── 실행 ─────────────────────────────────────────────────────
if __name__ == '__main__':
    PDF_PATH = '/sessions/vibrant-laughing-ramanujan/mnt/uploads/2023 3월 고3 수학.pdf'
    OUT_DIR  = Path('/sessions/vibrant-laughing-ramanujan/mnt/자동 pdf 분리기능')
    OUT_DIR.mkdir(exist_ok=True)

    problems = parse_math_pdf(PDF_PATH)

    # ── JSON 저장 ──
    out_json = OUT_DIR / '2023_3월_고3수학_파싱결과.json'
    export   = {
        'source'        : '2023 3월 고3 수학.pdf',
        'total_problems': len(problems),
        'subjects'      : sorted({p.subject for p in problems}),
        'problems'      : [asdict(p) for p in problems],
    }
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(export, f, ensure_ascii=False, indent=2)

    # ── 요약 출력 ──
    print(f"\n{'='*55}")
    print(f"✅ 파싱 완료 | 총 {len(problems)}개 문제")
    by_subj = {}
    for p in problems:
        by_subj.setdefault(p.subject, []).append(p)
    for subj in ['공통', '확률과통계', '미적분', '기하']:
        if subj not in by_subj:
            continue
        items = by_subj[subj]
        nos   = sorted(i.problem_no for i in items)
        scores = {i.problem_no: i.score for i in items}
        print(f"\n  [{subj}] {len(items)}문제")
        for no in nos:
            sc = scores[no]
            print(f"    문제{no:2d}: {sc}점")
    print(f"\n  JSON → {out_json}")
