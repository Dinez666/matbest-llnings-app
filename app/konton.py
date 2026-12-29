"""Konton, lösenord och inloggning."""

import hashlib
import hmac
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from .sprak import _

ROLES = {"admin": "Administratör", "familjeadmin": "Familjeadministratör", "medlem": "Familjemedlem"}
PLANNERS = ("admin", "familjeadmin")  # De som får planera och ändra allt utom kopplingar, nycklar och AI.
SESSION_DAYS = 30
MIN_PASSWORD, MAX_PASSWORD = 8, 200
NOT_FIRST = "Det finns redan ett konto. Logga in i stället."
MAX_FAILURES, MAX_FROM_ADDRESS, LOCK_SECONDS = 5, 20, 300
SCRYPT = {"n": 2**15, "r": 8, "maxmem": 64 * 1024 * 1024}
ROUNDS = 3  # OWASP:s rekommendation för de här värdena.
# Varje uträkning tar 32 MB. Utan gräns skulle många inloggningsförsök samtidigt fylla datorns minne.
AT_ONCE, PATIENCE = threading.BoundedSemaphore(2), 5


class KontoFel(Exception):
    """Fel med en text som kan visas för användaren."""


def roles_for(by):
    """Behörigheterna som någon med behörigheten by får dela ut."""
    return {key: label for key, label in ROLES.items() if by == "admin" or key != "admin"}


def _scrypt(password, salt, rounds):
    if not AT_ONCE.acquire(timeout=PATIENCE):
        raise KontoFel(_("Många försöker logga in just nu. Försök igen om en stund."))
    try:
        return hashlib.scrypt(password.encode(), salt=salt, p=rounds, **SCRYPT)
    finally:
        AT_ONCE.release()


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{ROUNDS}${salt.hex()}${_scrypt(password, salt, ROUNDS).hex()}"


def _is_weak(stored):
    """Äldre versioner sparade inte antalet varv, som då var ett."""
    return stored.count("$") == 1


def check_password(password, stored):
    rounds, salt, expected = ("1$" + stored if _is_weak(stored) else stored).split("$")
    actual = _scrypt(password, bytes.fromhex(salt), int(rounds))
    return hmac.compare_digest(actual, bytes.fromhex(expected))


# Jämförs mot när namnet inte finns, så att svarstiden inte avslöjar det.
UNKNOWN = hash_password(secrets.token_hex(16))


def _clean(name):
    """Samma namn blir samma text, även när mobilen skickar å som två tecken."""
    return " ".join(unicodedata.normalize("NFC", name).split())


def _token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Konton:
    def __init__(self, lager):
        self.lager = lager
        self._failures = {}
        self._lock = threading.Lock()

    def any(self):
        with self.lager.db() as db:
            return db.execute("SELECT 1 FROM anvandare").fetchone() is not None

    def all(self):
        with self.lager.db() as db:
            return [dict(r) for r in db.execute("SELECT id, namn, roll FROM anvandare ORDER BY svensk(namn)")]

    def find(self, name):
        """Kontots id och lösenord, eller None. Stora och små bokstäver spelar ingen roll."""
        name = _clean(name)
        with self.lager.db() as db:
            # Äldre versioner kunde ha både Åsa och åsa. Då gäller det som är skrivet exakt likadant.
            return db.execute("SELECT id, losenord FROM anvandare WHERE svensk(namn) = svensk(?) ORDER BY namn = ? DESC",
                              (name, name)).fetchone()

    @staticmethod
    def _valid_password(password):
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise KontoFel(_("Lösenordet ska ha mellan {low} och {high} tecken.", low=MIN_PASSWORD, high=MAX_PASSWORD))

    @staticmethod
    def _allowed_role(role, by):
        if role not in roles_for(by):
            raise KontoFel(_("Välj en behörighet."))

    @staticmethod
    def _protect_admin(db, user_id, by):
        """Bara en administratör får röra en administratörs konto. Annars går det att ta över det och komma åt nycklarna."""
        db.execute("BEGIN IMMEDIATE")  # Kontot kan inte få en annan behörighet mellan kontrollen och ändringen.
        row = db.execute("SELECT roll FROM anvandare WHERE id = ?", (user_id,)).fetchone()
        if by != "admin" and row and row["roll"] == "admin":
            raise KontoFel(_("Bara en administratör kan ändra en administratörs konto."))

    def create(self, name, password, role, first=False, by="admin"):
        """by är behörigheten hos den som skapar kontot."""
        name = _clean(name)
        if not 1 <= len(name) <= 40:
            raise KontoFel(_("Namnet ska ha mellan 1 och 40 tecken."))
        self._allowed_role(role, by)
        self._valid_password(password)
        if first and self.any():  # Sidan är öppen för alla, så försöket ska inte kosta någon uträkning.
            raise KontoFel(_(NOT_FIRST))
        hashed = hash_password(password)
        with self.lager.db() as db:
            # Villkoret i samma sats gör att två samtidiga försök inte kan skapa var sitt konto.
            made = db.execute("INSERT INTO anvandare (namn, losenord, roll) SELECT ?, ?, ? WHERE NOT EXISTS "
                              "(SELECT 1 FROM anvandare WHERE ? OR svensk(namn) = svensk(?))",
                              (name, hashed, role, first, name)).rowcount
        if not made:
            raise KontoFel(_(NOT_FIRST if first else "Namnet är upptaget."))

    def login(self, name, password, address):
        """Returnerar en sessionsnyckel, eller kastar KontoFel."""
        attempt = (address, _clean(name).casefold()[:40])
        with self._lock:
            now = time.monotonic()
            self._failures = {k: v for k, v in self._failures.items() if now - v[1] < LOCK_SECONDS}
            count, _when = self._failures.get(attempt, (0, 0))
            from_address = sum(tries for (where, _name), (tries, _when) in self._failures.items() if where == address)
            if count >= MAX_FAILURES or from_address >= MAX_FROM_ADDRESS:
                raise KontoFel(_("För många försök. Vänta fem minuter och försök igen."))
            self._failures[attempt] = (count + 1, now)
        user = self.find(name)
        correct = check_password(password[:MAX_PASSWORD], user["losenord"] if user else UNKNOWN)
        if not user or not correct:
            raise KontoFel(_("Fel namn eller lösenord."))
        with self._lock:
            self._failures.pop(attempt, None)
        if _is_weak(user["losenord"]):  # Nu när lösenordet är känt kan det hashas starkare.
            with self.lager.db() as db:
                db.execute("UPDATE anvandare SET losenord = ? WHERE id = ? AND losenord = ?",
                           (hash_password(password), user["id"], user["losenord"]))
        token = secrets.token_urlsafe(32)
        expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
        with self.lager.db() as db:
            db.execute("DELETE FROM sessioner WHERE slutar < ?", (datetime.now(timezone.utc).isoformat(),))
            db.execute("INSERT INTO sessioner VALUES (?, ?, ?)", (_token_key(token), user["id"], expires.isoformat()))
        return token

    def user(self, token):
        if not token:
            return None
        with self.lager.db() as db:
            row = db.execute(
                "SELECT a.id, a.namn, a.roll FROM sessioner s JOIN anvandare a ON a.id = s.anvandare "
                "WHERE s.nyckel = ? AND s.slutar > ?",
                (_token_key(token), datetime.now(timezone.utc).isoformat())).fetchone()
        return dict(row) if row else None

    def logout(self, token):
        with self.lager.db() as db:
            db.execute("DELETE FROM sessioner WHERE nyckel = ?", (_token_key(token),))

    def set_password(self, user_id, password, keep_token=None, by="admin"):
        """Byter lösenord och loggar ut kontot överallt, utom i keep_token."""
        self._valid_password(password)
        hashed = hash_password(password)
        with self.lager.db() as db:
            self._protect_admin(db, user_id, by)
            db.execute("UPDATE anvandare SET losenord = ? WHERE id = ?", (hashed, user_id))
            db.execute("DELETE FROM sessioner WHERE anvandare = ? AND nyckel != ?",
                       (user_id, _token_key(keep_token) if keep_token else ""))

    def change_own_password(self, user_id, old, new, token):
        with self.lager.db() as db:
            stored = db.execute("SELECT losenord FROM anvandare WHERE id = ?", (user_id,)).fetchone()["losenord"]
        if not check_password(old[:MAX_PASSWORD], stored):
            raise KontoFel(_("Det nuvarande lösenordet stämmer inte."))
        self.set_password(user_id, new, keep_token=token)

    def set_role(self, user_id, role, by="admin"):
        self._allowed_role(role, by)
        with self.lager.db() as db:
            self._protect_admin(db, user_id, by)
            db.execute("UPDATE anvandare SET roll = ? WHERE id = ?", (role, user_id))
            self._require_admin(db)

    def delete(self, user_id, by="admin"):
        with self.lager.db() as db:
            self._protect_admin(db, user_id, by)
            db.execute("DELETE FROM anvandare WHERE id = ?", (user_id,))
            self._require_admin(db)

    @staticmethod
    def _require_admin(db):
        if not db.execute("SELECT 1 FROM anvandare WHERE roll = 'admin'").fetchone():
            raise KontoFel(_("Det måste finnas minst en administratör."))
