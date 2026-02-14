S2_API_KEY="eFarelnOlw38NM9VcXanA5Teg7a1TO040zVV4aL4"
from typing import Any, Dict, List, Set, Tuple
import re
import requests
from flask import Flask, jsonify, request
import json
import time
import coordinates_api

app = Flask(__name__)
#backend because lives on server, listens to requests and responds to them

# Simple CORS header - allow all origins
@app.after_request
def after_request(response):
    #our server isnt blacklisting requests from anywhere
    response.headers.add('Access-Control-Allow-Origin', '*')
    return response

# ---- helpers ----

def s2_headers() -> Dict[str, str]:
    headers = {"Accept": "application/json"}
    if S2_API_KEY:
        headers["x-api-key"] = S2_API_KEY
    return headers

def s2_request(method: str, url: str, **kwargs) -> requests.Response:
    """
    Semantic Scholar request wrapper with retry/backoff for rate limits.
    Retries on 429 and 5xx responses.
    """
    max_attempts = 5
    base_sleep_secs = 1.5
    last_response: requests.Response = None

    for attempt in range(max_attempts):
        resp = requests.request(method, url, **kwargs)
        last_response = resp
        if resp.status_code < 400:
            return resp

        retryable = resp.status_code == 429 or 500 <= resp.status_code < 600
        if not retryable or attempt == max_attempts - 1:
            return resp

        retry_after = resp.headers.get("Retry-After")
        if retry_after and retry_after.isdigit():
            sleep_secs = max(1.0, float(retry_after))
        else:
            sleep_secs = base_sleep_secs * (2 ** attempt)
        print(f"[S2 retry] status={resp.status_code} attempt={attempt + 1}/{max_attempts} sleeping={sleep_secs:.1f}s")
        time.sleep(sleep_secs)

    return last_response

def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()

def author_name_matches(paper_authors: List[Dict[str, Any]], first: str, last: str) -> bool:
    first_n = norm(first)
    last_n = norm(last)
    if not first_n and not last_n:
        return True
    for a in paper_authors or []:
        name = norm(a.get("name", ""))
        if first_n and first_n not in name:
            continue
        if last_n and last_n not in name:
            continue
        return True
    return False

def pick_best_match(matches: List[Dict[str, Any]], first: str, last: str) -> Tuple[Dict[str, Any], bool]:
    """
    Returns (chosen_match, used_author_filter)
    If any match has an author that contains first+last, pick the first such match.
    Else pick the first item.
    """
    if not matches:
        raise ValueError("No matches returned")

    for m in matches:
        authors = m.get("authors") or []
        if author_name_matches(authors, first, last):
            return m, True

    return matches[0], False

def extract_author_ids_from_citations_payload(payload: Dict[str, Any]) -> Set[str]:
    ids: Set[str] = set()
    for item in payload.get("data", []) or []:
        citing = item.get("citingPaper") or item.get("paper") or item
        authors = (citing or {}).get("authors") if isinstance(citing, dict) else None
        if not authors:
            continue
        for a in authors:
            aid = a.get("authorId")
            if aid:
                ids.add(str(aid))
    return ids

def extract_author_paper_titles_from_citations_payload(payload: Dict[str, Any]) -> Dict[str, List[str]]:
    """Map each citing authorId to the list of citing paper titles they appear on."""
    author_to_titles: Dict[str, Set[str]] = {}
    for item in payload.get("data", []) or []:
        citing = item.get("citingPaper") or item.get("paper") or item
        if not isinstance(citing, dict):
            continue
        title = (citing.get("title") or "").strip()
        if not title:
            continue
        authors = citing.get("authors") or []
        for a in authors:
            aid = a.get("authorId")
            if not aid:
                continue
            aid_s = str(aid)
            if aid_s not in author_to_titles:
                author_to_titles[aid_s] = set()
            author_to_titles[aid_s].add(title)

    return {aid: sorted(list(titles)) for aid, titles in author_to_titles.items()}

def pick_citing_paper_url(citing: Dict[str, Any]) -> str:
    # Prefer Semantic Scholar paper URL, then arXiv abs URL, then OA PDF URL.
    direct_url = (citing.get("url") or "").strip()
    if direct_url:
        return direct_url

    external_ids = citing.get("externalIds") or {}
    if isinstance(external_ids, dict):
        arxiv_id = (external_ids.get("ArXiv") or "").strip()
        if arxiv_id:
            return f"https://arxiv.org/abs/{arxiv_id}"

    open_access_pdf = citing.get("openAccessPdf") or {}
    if isinstance(open_access_pdf, dict):
        pdf_url = (open_access_pdf.get("url") or "").strip()
        if pdf_url:
            return pdf_url

    return ""

def extract_author_paper_urls_from_citations_payload(payload: Dict[str, Any]) -> Dict[str, List[str]]:
    author_to_urls: Dict[str, Set[str]] = {}
    for item in payload.get("data", []) or []:
        citing = item.get("citingPaper") or item.get("paper") or item
        if not isinstance(citing, dict):
            continue
        paper_url = pick_citing_paper_url(citing)
        if not paper_url:
            continue
        authors = citing.get("authors") or []
        for a in authors:
            aid = a.get("authorId")
            if not aid:
                continue
            aid_s = str(aid)
            if aid_s not in author_to_urls:
                author_to_urls[aid_s] = set()
            author_to_urls[aid_s].add(paper_url)

    return {aid: sorted(list(urls)) for aid, urls in author_to_urls.items()}


# ---- route ----
@app.get("/findPaperCitations")
def find_paper_citations():
    paper_title = request.args.get("paperTitle", "").strip()
    author_first = request.args.get("authorFirstName", "").strip()
    author_last = request.args.get("authorLastName", "").strip()

    if not paper_title:
        return jsonify({
            "error": "Missing required query param: paperTitle",
            "example": "/findPaperCitations?paperTitle=...&authorFirstName=...&authorLastName=..."
        }), 400

    try:
        # 1) Title match search (no matchScore)
        match_url = f"{S2_BASE}/paper/search/match"
        match_params = {
            "query": paper_title,
            "fields": "paperId,title,authors"
        }
        time.sleep(1)
        r = s2_request("GET", match_url, params=match_params, headers=s2_headers(), timeout=DEFAULT_TIMEOUT_SECS)
        print(f"[S2 match] {r.status_code} {r.url} -> {r.text[:1000]}")
        #data looks like:"paperId": "b8b8d5655df1c6a71bbb713387863e34cc055332", 
        # #"title": "Detecting Language Model Attacks with Perplexity",
        # # "authors": [{"authorId": "2083980189", "name": "Gabriel Alon"}
        r.raise_for_status()
        match_json = r.json()

        matches = match_json.get("data") or []
        if not matches:
            return jsonify({"paperTitle": paper_title, "matchesFound": 0, "results": []}), 200

        chosen, used_author_filter = pick_best_match(matches, author_first, author_last)
        paper_id = chosen.get("paperId")
        if not paper_id:
            return jsonify({"error": "Semantic Scholar match response missing paperId"}), 502

        # 2) Fetch citations (GET, not POST) and collect authorIds
        citations_url = f"{S2_BASE}/paper/{paper_id}/citations"
        citations_params = {
            "fields": "citingPaper.authors,citingPaper.title,citingPaper.url,citingPaper.externalIds,citingPaper.openAccessPdf", #current experiment
            "limit": 80 #api limit reached here
        }
        #[{"citingPaper": {"paperId": "c5633cd7829d812ca1e2d316f07d048d726be023",
        # # "title": "TrojanPraise: Jailbreak LLMs via Benign Fine-Tuning", 
        # "authors": [{"authorId": "2321895643", "name": "Zhixin Xie"}
        time.sleep(1)
        rc = s2_request("GET", citations_url, params=citations_params, headers=s2_headers(), timeout=DEFAULT_TIMEOUT_SECS)
        print(f"[S2 citations] {rc.status_code} {rc.url} -> {rc.text[:500]}")
        print("--------")
        rc.raise_for_status()
        citations_json = rc.json()

        author_ids = sorted(list(extract_author_ids_from_citations_payload(citations_json)))
        author_to_paper_titles = extract_author_paper_titles_from_citations_payload(citations_json)
        author_to_paper_urls = extract_author_paper_urls_from_citations_payload(citations_json)
        if not author_ids:
            return jsonify({
                "matchedPaper": {"paperId": paper_id, "title": chosen.get("title")},
                "usedAuthorFilter": used_author_filter,
                "citingAuthors": []
            }), 200

        # 3) Batch author lookup for affiliations
        author_batch_url = f"{S2_BASE}/author/batch"
        author_batch_params = {"fields": "name,affiliations"}
        body = {"ids": author_ids}
        time.sleep(1)
        ra = s2_request(
            "POST",
            author_batch_url,
            params=author_batch_params,
            json=body,
            headers={**s2_headers(), "Content-Type": "application/json"},
            timeout=DEFAULT_TIMEOUT_SECS,
        )
        #data looks like:  {"authorId": "11269472", "name": "I. Masi", "affiliations": []},
        print(f"[S2 author batch] {ra.status_code} {ra.url} -> {ra.text[:500]}")
        #ra.url wont give you the detail for post type request from opening url you'd have to use postman
        ra.raise_for_status()
        authors_json = ra.json()

        citing_authors_out = []
        if isinstance(authors_json, list):
            print("Searching Affiliations")
            for a in authors_json:
                coordinates = []
                if len(a.get("affiliations")) != 0:
                    print("attempting to get coordinates for", a.get("affiliations"))
                    coordinates = coordinates_api.get_coordinates(a.get("affiliations"))
                else:
                    coordinates = []
                author_id = str(a.get("authorId")) if a.get("authorId") is not None else ""
                paper_titles = author_to_paper_titles.get(author_id, [])
                paper_urls = author_to_paper_urls.get(author_id, [])
                citing_authors_out.append({
                    "authorId": a.get("authorId"),
                    "name": a.get("name"),
                    "paper_name": paper_titles[0] if paper_titles else "",
                    "paper_names": paper_titles,
                    "paper_url": paper_urls[0] if paper_urls else "",
                    "paper_urls": paper_urls,
                    "affiliations": a.get("affiliations") or [],
                    "coordinates": coordinates
                    #need to append titles list by looking for citations with same author name then add it here
                })
        else:
            citing_authors_out = authors_json

        raw_count = sum(1 for a in citing_authors_out if a.get("affiliations"))
        total_count = len(citing_authors_out)
        pct_with_affiliations = (raw_count / total_count * 100) if total_count else 0.0
        print(f"Authors with non-empty affiliations: {raw_count} ({pct_with_affiliations:.2f}%)")

        # write citing authors to a local JSON file
        out_path = "experimental_data/citing_authors_out.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(citing_authors_out, f, ensure_ascii=False, indent=2)

        return jsonify({
            #python may be reordering it when presenting in the web app when run
            "matchedPaper": {
                "paperId": paper_id,
                "title": chosen.get("title"),
                "matchedByTitleQuery": paper_title,
                "authorProvided": {"first": author_first, "last": author_last},
            },
            "usedAuthorFilter": used_author_filter,
            "citingAuthors": citing_authors_out
        }), 200

    except requests.HTTPError as e:
        resp_text = ""
        try:
            resp_text = e.response.text if e.response is not None else ""
        except Exception:
            pass
        return jsonify({"error": "Upstream Semantic Scholar API error", "details": str(e), "response": resp_text[:2000]}), 502
    except Exception as e:
        return jsonify({"error": "Server error", "details": str(e)}), 500

S2_BASE = "https://api.semanticscholar.org/graph/v1"
DEFAULT_TIMEOUT_SECS = 20

if __name__ == "__main__":
    app.run(debug=True, port=5000)
#example
#    #/findPaperCitations?paperTitle=Detecting Language Model Attacks with Perplexity&authorFirstName=Gabriel&authorLastName=Alon
#http://127.0.0.1:5000/findPaperCitations?paperTitle=Detecting Language Model Attacks with Perplexity&authorFirstName=Gabriel&authorLastName=Alon
