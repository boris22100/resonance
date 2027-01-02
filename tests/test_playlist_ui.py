from pathlib import Path

from bs4 import BeautifulSoup


def load_page():
    html = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text()
    return BeautifulSoup(html, "html.parser")


def test_import_tab_is_initially_hidden_and_accessible():
    soup = load_page()
    tab = soup.find(id="importTab")
    panel = soup.find(id="importPanel")
    assert tab["role"] == "tab"
    assert tab["aria-controls"] == "importPanel"
    assert tab["aria-selected"] == "false"
    assert tab.has_attr("hidden")
    assert panel["role"] == "tabpanel"
    assert panel["aria-labelledby"] == "importTab"
    assert panel.has_attr("hidden")
    download_tab = soup.find(id="downloadTab")
    assert download_tab["aria-controls"] == "downloadPanel"
    assert soup.find(id="downloadPanel")["aria-labelledby"] == "downloadTab"


def test_import_form_has_labels_limits_and_private_write_warning():
    soup = load_page()
    for element_id in ("importProvider", "importUrl", "importName", "importGo"):
        element = soup.find(id=element_id)
        assert element is not None
        if element.name == "input" or element.name == "select":
            assert soup.find("label", attrs={"for": element_id}) is not None
    url = soup.find(id="importUrl")
    assert url["type"] == "url"
    assert url["required"] is not None
    assert url["maxlength"] == "2048"
    assert soup.find(id="importName")["maxlength"] == "100"
    assert soup.find(id="importProvider").has_attr("disabled")
    assert soup.find(id="importGo").has_attr("disabled")
    text = soup.find(id="importForm").get_text(" ", strip=True)
    assert "playlist privée" in text
    assert "500 titres" in text
    assert "lots de 100" in text
    assert "Aucun fichier audio ne sera téléchargé" in text
    for source in ("Spotify", "Apple Music", "Deezer", "YouTube Music"):
        assert source in soup.find(id="importPanel").get_text(" ", strip=True)


def test_html_ids_are_unique_and_tabs_have_a_keyboard_navigation_handler():
    soup = load_page()
    ids = [tag["id"] for tag in soup.find_all(attrs={"id": True})]
    assert len(ids) == len(set(ids))
    script = soup.find("script").get_text()
    assert "$('.tabs').onkeydown" in script
    assert "ArrowLeft" in script and "ArrowRight" in script
    assert "connected.tidal=tidal.logged_in;connected.qobuz=qobuz.logged_in" in script
    assert "$('#importTab').hidden=!any" in script


def test_import_report_refresh_preserves_open_details():
    script = load_page().find("script").get_text()
    assert 'data-report-key="${esc(reportPrefix)}-matched"' in script
    assert 'data-report-key="${esc(reportPrefix)}-unmatched"' in script
    assert "document.querySelectorAll('#importJobs details.report[open]')" in script
    assert "report.open=openReports.has(report.dataset.reportKey)" in script


def test_ambiguous_import_review_has_explicit_choices_and_preserves_selection():
    script = load_page().find("script").get_text()
    assert "review:'À valider'" in script
    assert 'data-review-job="${esc(j.id)}"' in script
    assert 'value="" required' in script
    assert "candidate_id:choice||null" in script
    assert "review_id:form.dataset.reviewId" in script
    assert "const reviewChoices=new Map" in script
    assert "input.checked=input.value===choice" in script
