
import uuid
import json
import traceback
from typing import List, Dict, Any, Optional
from sqlalchemy.orm.attributes import flag_modified
from backend.db.models.notebook import Notebook as DBNotebook
from backend.db.models.user import User as DBUser
from backend.task_manager import Task
from backend.security import validate_url, safe_requests_get
from ascii_colors import trace_exception


def handle_partial_notebook(db, notebook_id, username):
    """
    Ensures a partially created notebook is properly saved and accessible.
    """
    user = db.query(DBUser).filter(DBUser.username == username).first()
    if not user:
        return None

    notebook = db.query(DBNotebook).filter(
        DBNotebook.id == notebook_id,
        DBNotebook.owner_user_id == user.id
    ).first()

    if notebook:
        # Ensure the notebook has at least one tab if it doesn't have any
        if not notebook.tabs:
            notebook.tabs = [{
                "id": str(uuid.uuid4()),
                "title": "Main",
                "type": "markdown",
                "content": "This notebook was partially created. Some content may be missing.",
                "images": []
            }]

        # Initialize artefacts if None
        if notebook.artefacts is None:
            notebook.artefacts = []

        # Commit any changes
        db.commit()
        db.refresh(notebook)

    return notebook


def _add_artefact(notebook, title, content):
    """Helper to add a text artefact to a notebook."""
    if notebook.artefacts is None:
        notebook.artefacts = []

    current = list(notebook.artefacts) if notebook.artefacts else []
    # Avoid duplicates
    if any(a.get('filename') == title for a in current):
        return

    current.append({
        "filename": title,
        "content": content,
        "type": "text",
        "is_loaded": True
    })
    notebook.artefacts = current


def _ingest_notebook_sources_task(
    task: Task,
    username: str,
    notebook_id: str,
    urls: Optional[List[str]] = None,
    youtube_configs: Optional[List[Dict[str, str]]] = None,
    wikipedia_urls: Optional[List[str]] = None,
    google_search_queries: Optional[List[str]] = None,
    arxiv_queries: Optional[List[str]] = None,
    initial_prompt: Optional[str] = None,
    target_tab_id: Optional[str] = None,
    arxiv_config: Optional[Dict[str, Any]] = None,
    arxiv_selected_list: Optional[List[Dict[str, Any]]] = None
):
    task.log("Starting production ingestion...")
    task.set_progress(5)

    url_list = urls or []
    yt_list = youtube_configs or []
    wiki_list = wikipedia_urls or []
    google_list = google_search_queries or []
    arxiv_list = arxiv_queries or []
    arxiv_selected = arxiv_selected_list or []

    total_ops = len(url_list) + len(yt_list) + len(wiki_list) + len(google_list) + len(arxiv_list) + len(arxiv_selected)
    current_op = 0

    with task.db_session_factory() as db:
        # Defense-in-depth IDOR guard (CWE-639): resolve the owner and refuse to
        # touch a notebook that does not belong to the requesting username. The
        # router endpoints already enforce this, but the task is also reachable
        # via internal chaining, so it must enforce ownership itself.
        owner = db.query(DBUser).filter(DBUser.username == username).first()
        notebook = (
            db.query(DBNotebook)
            .filter(DBNotebook.id == notebook_id, DBNotebook.owner_user_id == owner.id)
            .first()
            if owner
            else None
        )
        if not notebook:
            task.log("Notebook not found for this user", "ERROR")
            return

        if notebook.artefacts is None:
            notebook.artefacts = []

        db.refresh(notebook)

        # 1. Wikipedia Ingestion
        if wiki_list:
            try:
                import pipmaster as pm
                if not pm.is_installed("wikipedia"):
                    pm.install("wikipedia")
                import wikipedia

                for query in wiki_list:
                    if task.cancellation_event.is_set():
                        break
                    try:
                        validate_url(query)
                    except ValueError as e:
                        task.log(f"SSRF protection blocked wikipedia url {query}: {e}", "WARNING")
                        continue
                    task.log(f"Fetching Wikipedia: {query}")
                    try:
                        page_title = query.split('/')[-1].replace('_', ' ') if 'wikipedia.org' in query else query
                        try:
                            page = wikipedia.page(page_title, auto_suggest=False)
                        except Exception:
                            task.log(f"Exact match failed for {page_title}, trying suggestion...", "INFO")
                            page = wikipedia.page(page_title, auto_suggest=True)

                        _add_artefact(notebook, f"Wikipedia: {page.title}", page.content)
                        db.flush()
                    except Exception as e:
                        task.log(f"Wikipedia error for {query}: {str(e)}", "WARNING")
                    current_op += 1
                    if total_ops > 0:
                        task.set_progress(int(current_op / total_ops * 90))
            except Exception as e:
                task.log(f"Wikipedia system error: {e}", "ERROR")

        # 2. Web URLs Ingestion
        if url_list:
            try:
                from scrapemaster import ScrapeMaster
                for url in url_list:
                    if task.cancellation_event.is_set():
                        break
                    try:
                        validate_url(url)
                    except ValueError as e:
                        task.log(f"SSRF protection blocked url {url}: {e}", "WARNING")
                        continue
                    task.log(f"Scraping Web: {url}")
                    try:
                        scraper = ScrapeMaster(url)
                        content = scraper.scrape_markdown()
                        if content:
                            _add_artefact(notebook, f"Web: {url}", content)
                            db.flush()
                    except Exception as e:
                        task.log(f"Scrape failed for {url}: {e}", "WARNING")
                    current_op += 1
                    if total_ops > 0:
                        task.set_progress(int(current_op / total_ops * 90))
            except Exception as e:
                task.log(f"Scrape system error: {e}", "ERROR")

        # 3. YouTube Ingestion
        if yt_list:
            try:
                from youtube_transcript_api import YouTubeTranscriptApi
                for yt in yt_list:
                    if task.cancellation_event.is_set():
                        break
                    url = yt.get('url') if isinstance(yt, dict) else yt
                    lang = yt.get('lang', 'en') if isinstance(yt, dict) else 'en'
                    task.log(f"Fetching YouTube [{lang}]: {url}")
                    try:
                        vid = None
                        if "v=" in url:
                            vid = url.split("v=")[1].split("&")[0]
                        elif "youtu.be/" in url:
                            vid = url.split("youtu.be/")[1]

                        if vid:
                            try:
                                vtapi = YouTubeTranscriptApi()
                                ts = vtapi.fetch(vid, languages=[lang])
                            except Exception:
                                ytt = YouTubeTranscriptApi()
                                try:
                                    ts = ytt.fetch(vid, languages=[lang])
                                except Exception:
                                    ts = ytt.fetch(vid)

                            def extract_text(item):
                                if isinstance(item, dict):
                                    return item.get('text', '')
                                return getattr(item, 'text', '')

                            txt = " ".join([extract_text(t) for t in ts])
                            _add_artefact(notebook, f"YouTube: {url}", txt)
                            db.flush()
                    except Exception as e:
                        error_trace = traceback.format_exc()
                        task.log(f"YouTube failed for {url}: {e}\nTraceback:\n{error_trace}", "WARNING")
                    current_op += 1
                    if total_ops > 0:
                        task.set_progress(int(current_op / total_ops * 90))
            except Exception as e:
                error_trace = traceback.format_exc()
                task.log(f"YouTube system error: {e}\nTraceback:\n{error_trace}", "ERROR")

        # 4. Google Search Ingestion
        if google_list:
            user = db.query(DBUser).filter(DBUser.username == username).first()
            if not user or not user.google_api_key or not user.google_cse_id:
                task.log("Google Search skipped: User API Key or CSE ID missing.", "WARNING")
            else:
                try:
                    from googleapiclient.discovery import build as google_build
                    from scrapemaster import ScrapeMaster

                    service = google_build("customsearch", "v1", developerKey=user.google_api_key)

                    for query in google_list:
                        if task.cancellation_event.is_set():
                            break
                        task.log(f"Google Search: {query}")
                        try:
                            res = service.cse().list(q=query, cx=user.google_cse_id, num=5).execute()
                            items = res.get('items', [])

                            if items:
                                summary_text = f"Search Results for '{query}':\n\n" + "\n".join([f"## {item.get('title')}\nLink: {item.get('link')}\n{item.get('snippet')}\n" for item in items])
                                _add_artefact(notebook, f"Search Summary: {query}", summary_text)

                                for i, item in enumerate(items[:3]):
                                    if task.cancellation_event.is_set():
                                        break
                                    link = item.get('link')
                                    task.log(f"Scraping result {i+1}: {link}")
                                    try:
                                        scraper = ScrapeMaster(link)
                                        content = scraper.scrape_markdown()
                                        if content:
                                            _add_artefact(notebook, f"Web: {item.get('title')}", content)
                                            db.flush()
                                    except Exception as e:
                                        task.log(f"Failed to scrape {link}: {e}", "WARNING")

                                db.flush()
                            else:
                                task.log(f"No results for query: {query}", "INFO")

                        except Exception as e:
                            task.log(f"Error searching '{query}': {e}", "ERROR")

                        current_op += 1
                        if total_ops > 0:
                            task.set_progress(int(current_op / total_ops * 90))
                except ImportError:
                    task.log("Google API Client library not installed.", "ERROR")
                except Exception as e:
                    task.log(f"Google Search system error: {e}", "ERROR")

        # 5. Arxiv Queries (Legacy/Manual list)
        if arxiv_list:
            try:
                import pipmaster as pm
                if not pm.is_installed("arxiv"):
                    pm.install("arxiv")
                import arxiv

                client = arxiv.Client()

                for query in arxiv_list:
                    if task.cancellation_event.is_set():
                        break
                    task.log(f"Arxiv Search: {query}")
                    try:
                        search = arxiv.Search(
                            query=query,
                            max_results=3,
                            sort_by=arxiv.SortCriterion.Relevance
                        )
                        results = client.results(search)
                        found_any = False

                        for r in results:
                            found_any = True
                            content = f"# {r.title}\n\n"
                            content += f"**Authors:** {', '.join([a.name for a in r.authors])}\n"
                            content += f"**Published:** {r.published.strftime('%Y-%m-%d')}\n"
                            content += f"**PDF:** {r.pdf_url}\n\n"
                            content += "## Abstract\n"
                            content += r.summary
                            _add_artefact(notebook, f"Arxiv: {r.title}", content)
                            db.flush()

                        if not found_any:
                            task.log(f"No Arxiv results for: {query}", "INFO")
                    except Exception as e:
                        task.log(f"Error searching Arxiv for '{query}': {e}", "ERROR")

                    current_op += 1
                    if total_ops > 0:
                        task.set_progress(int(current_op / total_ops * 90))
            except Exception as e:
                task.log(f"Arxiv system error: {e}", "ERROR")

        # 6. Selected Arxiv Ingestion (Specific user selection)
        if arxiv_selected:
            try:
                import pipmaster as pm
                if not pm.is_installed("arxiv"):
                    pm.install("arxiv")
                import requests

                for item in arxiv_selected:
                    if task.cancellation_event.is_set():
                        break
                    title = item.get('title', 'Unknown')
                    pdf_url = item.get('pdf_url', '')
                    summary = item.get('summary', '')
                    ingest_full = item.get('ingest_full', False)
                    task.log(f"Processing Arxiv Selection: {title}")

                    if not ingest_full:
                        content = f"# {title}\n\n"
                        authors = item.get('authors', [])
                        content += f"**Authors:** {', '.join(authors) if isinstance(authors, list) else authors}\n"
                        content += f"**PDF:** {pdf_url}\n\n## Abstract\n{summary}"
                        _add_artefact(notebook, f"Arxiv Abstract: {title}", content)
                        db.flush()
                    else:
                        task.log(f"Downloading PDF: {pdf_url}")
                        try:
                            try:
                                response = safe_requests_get(pdf_url, timeout=30)
                            except ValueError as e:
                                task.log(f"SSRF protection blocked pdf_url {pdf_url}: {e}", "WARNING")
                                continue
                            if response.status_code == 200:
                                import tempfile
                                import os
                                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tf:
                                    for chunk in response.iter_content(chunk_size=8192):
                                        if chunk:
                                            tf.write(chunk)
                                    tf_path = tf.name

                                try:
                                    from docling.document_converter import DocumentConverter
                                    converter = DocumentConverter()
                                    res = converter.convert(tf_path)
                                    md = res.document.export_to_markdown()
                                    _add_artefact(notebook, f"Arxiv Paper: {title}", md)
                                    db.flush()
                                except ImportError:
                                    task.log("Docling not available, cannot convert PDF.", "WARNING")
                                except Exception as e:
                                    task.log(f"Conversion failed: {e}", "ERROR")
                                finally:
                                    try:
                                        if os.path.exists(tf_path):
                                            os.unlink(tf_path)
                                    except Exception:
                                        pass
                            else:
                                task.log(f"Failed to download PDF {pdf_url}", "WARNING")
                        except Exception as e:
                            task.log(f"Error processing PDF {pdf_url}: {e}", "ERROR")

                    current_op += 1
                    if total_ops > 0:
                        task.set_progress(int(current_op / total_ops * 90))
            except Exception as e:
                task.log(f"Arxiv selected error: {e}", "ERROR")

        if notebook.artefacts is None:
            notebook.artefacts = []

        db.flush()

        if notebook.artefacts:
            try:
                db.refresh(notebook, ['artefacts'])
                flag_modified(notebook, "artefacts")
            except Exception as e:
                task.log(f"Note: Could not flag artefacts modified (non-critical): {e}", "INFO")

        db.commit()
        db.refresh(notebook)

        if task.cancellation_event.is_set():
            task.log("Task cancelled by user. Saving partial notebook state.", "WARNING")
            with task.db_session_factory() as db2:
                handle_partial_notebook(db2, notebook_id, username)
            return

        if not task.cancellation_event.is_set() and initial_prompt and initial_prompt.strip():
            db.refresh(notebook)

            task.log(f"Transitioning to Production Phase: {notebook.type}")
            task.set_progress(95)

            from backend.tasks.notebook_tasks import _process_notebook_task

            action = 'initial_process'
            if notebook.type == 'youtube_video':
                action = 'generate_script'
            elif notebook.type == 'book_building':
                action = 'generate_book_plan'

            try:
                _process_notebook_task(
                    task=task,
                    username=username,
                    notebook_id=notebook_id,
                    prompt=initial_prompt,
                    input_tab_ids=[],
                    action=action,
                    target_tab_id=target_tab_id,
                    selected_artefacts=[]
                )
            except Exception as e:
                task.log(f"Chained Production Task Failed: {str(e)}", "ERROR")
                trace_exception(e)
        else:
            task.log("No synthesis prompt provided. Notebook ready for manual interaction.", "INFO")

    task.set_progress(100)
    task.log("Pipeline processing completed.")


def _convert_file_with_docling_task(task: Task, username: str, notebook_id: str, file_path: str, original_filename: str):
    task.log(f"Converting document: {original_filename}...")
    try:
        from docling.document_converter import DocumentConverter
        converter = DocumentConverter()
        result = converter.convert(file_path)
        md = result.document.export_to_markdown()

        with task.db_session_factory() as db:
            # Defense-in-depth IDOR guard (CWE-639): only the notebook owner may
            # have artefacts written into their notebook by this task.
            owner = db.query(DBUser).filter(DBUser.username == username).first()
            notebook = (
                db.query(DBNotebook)
                .filter(DBNotebook.id == notebook_id, DBNotebook.owner_user_id == owner.id)
                .first()
                if owner
                else None
            )
            if notebook:
                if notebook.artefacts is None:
                    notebook.artefacts = []
                    db.flush()
                    db.refresh(notebook, ['artefacts'])

                _add_artefact(notebook, f"File: {original_filename}", md)
                db.flush()

                try:
                    flag_modified(notebook, "artefacts")
                except Exception as e:
                    task.log(f"Note: Could not flag modified (non-critical): {e}", "INFO")

                db.commit()
        task.set_progress(100)
        task.log(f"File {original_filename} ingested.")
    except Exception as e:
        task.log(f"File conversion error: {e}", "ERROR")
        trace_exception(e)
