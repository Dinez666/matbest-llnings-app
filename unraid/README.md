# Matbeställning på Unraid

Med mallen installerar och uppdaterar ni appen från fliken Docker i Unraid.

## Det här ska fyllas i

**I Unraid**

- **Port**: porten som ni öppnar appen på. Låt `1356` stå om den är ledig, annars
  till exempel `1357`.
- **Datamapp**: där allt sparas. Låt `/mnt/user/appdata/matbestallning` stå.
- **Proxyns adress**, under Show more settings: lämna tomt på hemmanätet. Ligger
  appen bakom en proxy med https, skriv proxyns adress, till exempel
  `192.168.1.5` eller `172.18.0.0/16`.

Låt de andra fälten stå som de är.

**I appen**, i guiden som startar när det första kontot är skapat

1. **Nycklar**: en gratis nyckel för priserna, från
   [Primat](https://primat.nu/konto) för svenska butiker eller
   [Prej](https://prej.dk/api) för danska. Och minst en AI:
   [Claude](https://platform.claude.com/settings/keys),
   [OpenAI](https://platform.openai.com/api-keys),
   [Gemini](https://aistudio.google.com/apikey) eller en egen Ollama. Kör ni
   Ollama på samma Unraid är adressen `http://host.docker.internal:11434`.
2. **AI**: vilken AI som ska användas.
3. **Familjen**: antal vuxna och barn, måltider, köksutrustning och allergier.
4. **Butik**: land, och sedan ort, postnummer eller butikens namn. I Danmark en kedja.
5. **Kopplingar**, om ni vill: adressen till Mealie, till exempel
   `http://192.168.1.10:9925`, och en nyckel från er profil där. Länken till Home
   Assistant finns också här.
6. **Användare**: namn och lösenord till resten av familjen.

Nycklarna ska inte in i Unraid. Appen sparar dem krypterade, men mallen ligger
i klartext på Unraids usb-minne.

## Installera

Kommandona körs i Unraids terminal, knappen `>_` uppe till höger.

**1. Hämta mallen.** Den följer med appen.

```sh
docker pull ghcr.io/dinez666/matbestallning-app &&
mkdir -p /boot/config/plugins/dockerMan/templates-user &&
docker run --rm ghcr.io/dinez666/matbestallning-app cat unraid.xml \
  > /boot/config/plugins/dockerMan/templates-user/my-Matbestallning.xml
```

Kör det bara första gången. Unraid sparar era egna värden i samma fil.

**2. Installera.** Öppna Docker och tryck på Add Container. Välj Matbestallning
under User templates i listan Template. Gå igenom fälten ovan och tryck på Apply.
Slå sedan på Autostart, så startar appen med servern.

**3. Skapa det första kontot.** Tryck på appens ikon och välj WebUI, eller öppna
`http://<unraids-ip>:1356`. Gör det direkt, för den som öppnar appen först blir
administratör.

## Uppdatera

Tryck på Check for Updates under Docker och sedan på apply update vid appen. En
ny version finns några minuter efter varje ändring i `main`, om testerna går
igenom. Databasen kopieras innan den nya versionen startar.

## Flytta hit från Docker Compose

Gör det här före steg 2, från den gamla mappen med `compose.yaml`. Då följer
konton, recept och listor med.

```sh
docker compose down
mkdir -p /mnt/user/appdata/matbestallning
cp -a data/. /mnt/user/appdata/matbestallning/
```

Körs den gamla på en annan dator, stoppa den och kopiera över allt i `data` till
samma mapp. Filen `hemlig.nyckel` måste med, annars får nycklarna fyllas i på nytt.

## Skydda data

- Ta med datamappen i er säkerhetskopia av `appdata`. Hur ni återställer står i
  [Installation och drift](../docs/drift.md#databasen).
- Öppna Shares, `appdata`, SMB Security Settings och välj No vid Export, eller
  Private vid Security. Annars kan alla på nätverket läsa filerna i mappen.
- Öppna inte porten mot internet.

## Om något krånglar

| Det här händer | Gör så här |
| --- | --- |
| `not available` i stället för `up-to-date` | Unraid når inte ghcr.io just nu. Försök igen om en stund. |
| `port is already allocated` | Något annat använder porten. Välj en annan, till exempel `1357`. |
| Appens ikon saknas | Unraid hämtar den från appen när den har startat. Ladda om sidan. Har ni bytt port, ändra den även i Icon URL, under Advanced View. |
| Ingen administratör minns lösenordet | `docker exec -it Matbestallning python -m app.aterstall` |
