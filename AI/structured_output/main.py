import logging
import os
import sys
from datetime import datetime, timezone
from dotenv import load_dotenv

import requests
from openai import OpenAI
from pydantic import BaseModel


BASE_URL = "https://verkehr.autobahn.de/o/autobahn"
logger = logging.getLogger(__name__)

load_dotenv("../.env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = os.getenv("OPENAI_MODEL")


class Verkehrsmeldung(BaseModel):
    autobahn: str
    titel: str
    ort: str
    beschreibung: str


class Verkehrslage(BaseModel):
    abgerufen_utc: str
    hinweis: str
    meldungen: list[Verkehrsmeldung]


def get_json(path: str) -> dict:
    logger.debug("Rufe Autobahn-API ab: %s", path or "/")
    response = requests.get(f"{BASE_URL}/{path}", timeout=20)
    response.raise_for_status()
    return response.json()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("Bitte OPENAI_API_KEY als Umgebungsvariable setzen.")

    # Liste der Autobahnen abrufen
    roads_data = get_json("")
    roads = roads_data.get("roads", [])
    logger.info("%d Autobahnen gefunden.", len(roads))

    # Verkehrsmeldungen je Autobahn abrufen
    alle_meldungen = []
    for road in roads:
        try:
            data = get_json(f"{road}/services/warning")
            for meldung in data.get("warning", []):
                alle_meldungen.append({
                    "autobahn": road,
                    **meldung,
                })
        except requests.RequestException as exc:
            logger.warning("Autobahn %s übersprungen: %s", road, exc)

    logger.info("%d Verkehrsmeldungen abgerufen; frage OpenAI an.", len(alle_meldungen))
    client = OpenAI()
    result = client.responses.parse(
        model=MODEL,
        instructions=(
            "Wähle aus den gelieferten Autobahn-Verkehrsmeldungen nur solche aus, bei denen eindeutig eine Fahrspur gesperrt ist. "
            "Erfinde oder ergänze keine Informationen. "
            "Gib die Meldungstexte knapp und sinngemäß auf Deutsch wieder. "
        ),
        input=f"Aktuelle Meldungen der Autobahn-API:\n{alle_meldungen}",
        text_format=Verkehrslage,
    )

    if result.usage is None:
        logger.warning("OpenAI hat keine Nutzungsstatistik zurückgegeben.")
    else:
        logger.info(
            "OpenAI-Statistik: %d Eingabe-, %d Ausgabe-, %d Tokens gesamt.",
            result.usage.input_tokens,
            result.usage.output_tokens,
            result.usage.total_tokens,
        )

    lage = result.output_parsed
    if lage is None:
        sys.exit("Es wurde keine strukturierte Antwort zurückgegeben.")

    logger.info("%d Meldungen für Bayern ausgewählt.", len(lage.meldungen))
    lage.abgerufen_utc = datetime.now(timezone.utc).isoformat()
    lage.hinweis = (
        "Quelle: Autobahn API. Erfasst werden Autobahnmeldungen; "
        "keine Bundes- oder Landstraßen. Die Zuordnung zu Bayern erfolgt "
        "anhand der Meldungstexte."
    )
    print(lage.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
