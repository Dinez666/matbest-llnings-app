"""Mallen för Unraid måste stämma med appen. Annars märks felet först när någon installerar den."""

import inspect
from pathlib import Path
from xml.etree import ElementTree

import uvicorn.config

from app import starta

ROOT = Path(__file__).parent.parent
TEMPLATE = ElementTree.parse(ROOT / "unraid/matbestallning.xml").getroot()
FIELDS = {field.get("Type"): field for field in TEMPLATE.iter("Config")}


def test_port_and_icon():
    port = FIELDS["Port"]
    assert f"EXPOSE {port.get('Target')}\n" in (ROOT / "Dockerfile").read_text()
    assert f"[PORT:{port.get('Target')}]" in TEMPLATE.findtext("WebUI")
    assert f"${{PORT:-{port.text}}}:{port.get('Target')}" in (ROOT / "compose.yaml").read_text()
    # Unraid hämtar ikonen från appen själv och kan bara visa png.
    path = TEMPLATE.findtext("Icon").removeprefix(f"http://127.0.0.1:{port.text}/")
    assert (ROOT / "app" / path).read_bytes().startswith(b"\x89PNG")


def test_data_folder_is_the_one_the_app_uses():
    assert FIELDS["Path"].get("Target") == str(starta.DATA) and FIELDS["Path"].get("Mode") == "rw"


def test_proxy_address_is_read_by_the_server():
    assert f'"{FIELDS["Variable"].get("Target")}"' in inspect.getsource(uvicorn.config)


def test_every_field_says_what_to_fill_in():
    fields = list(TEMPLATE.iter("Config"))
    assert len(fields) == len(FIELDS)
    guide = (ROOT / "unraid/README.md").read_text()
    for field in fields:
        assert field.get("Description") and "<" not in field.get("Description")  # Unraid tar bort taggar.
        assert field.get("Default") == (field.text or "")
        assert f"- **{field.get('Name')}**" in guide


def test_unraid_gets_the_app_that_github_builds():
    image = TEMPLATE.findtext("Repository")
    assert image == image.lower()
    assert f"IMAGE: {image}\n" in (ROOT / ".github/workflows/tester.yml").read_text()
    assert image.removesuffix(":latest") in (ROOT / "unraid/README.md").read_text()
