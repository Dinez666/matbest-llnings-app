"""Ett långt arbete i taget i bakgrunden, som sidorna kan visa läget för."""

import logging
import threading

from .ai import AiFel
from .mealie import MealieFel
from .priskalla import PrisFel
from .recept import ReceptFel
from .sprak import _

log = logging.getLogger("uvicorn.error")


class Jobb:
    def __init__(self):
        self._lock = threading.Lock()
        self.running, self.text, self.error = False, "", ""
        self._doing, self._waiting = None, []

    def progress(self, text):
        self.text = text

    def start(self, text, work, *args):
        """Startar arbetet. Returnerar False om ett annat redan pågår, men inte när någon bara har tryckt två gånger."""
        with self._lock:
            if self.running:
                return self._doing == (work, args)
            self.running, self.text, self.error, self._doing = True, text, "", (work, args)
        threading.Thread(target=self._run, args=(work, args), daemon=True).start()
        return True

    def later(self, work):
        """Kör work när arbetet som pågår är klart. Returnerar False om inget pågår."""
        with self._lock:
            if self.running and work not in self._waiting:
                self._waiting.append(work)
            return self.running

    def _finish(self):
        """Gör det som har väntat innan arbetet räknas som klart, så att sidorna visar allt när de laddas om."""
        while True:
            with self._lock:
                if not self._waiting:
                    self.running = False
                    return
                work = self._waiting.pop(0)
            try:
                work()
            except Exception:
                log.exception("Det som väntade på bakgrundsarbetet misslyckades")

    def _run(self, work, args):
        try:
            work(*args)
        except (AiFel, MealieFel, PrisFel, ReceptFel) as error:
            self.error = str(error)
        except Exception:
            log.exception("Bakgrundsarbetet misslyckades")
            self.error = _("Något gick fel i appen. Detaljerna finns i loggen: docker compose logs")
        finally:
            self._finish()
