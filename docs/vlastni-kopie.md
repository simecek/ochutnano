# Vlastní kopie aplikace

Výsledkem bude tvoje vlastní sbírka na adrese jako `https://moje-recepty.fastapicloud.dev`, s tvými
hesly a prázdnou databází. S původní sbírkou nebude nijak propojená. Všechno naklikáš v prohlížeči,
programovat ani nic instalovat nemusíš.

## Co budeš potřebovat

| Služba | K čemu je | Cena |
|---|---|---|
| [GitHub](https://github.com) | tvoje kopie kódu | zdarma |
| [Neon](https://neon.com) | databáze, tady budou recepty i fotky | plán Free, bez platební karty |
| [FastAPI Cloud](https://fastapicloud.com) | tady aplikace běží | plán Hobby, bez platební karty |

Hodí se i **správce hesel**, protože si budeš ukládat pár hesel a jeden klíč. Na přidávání receptů
budeš chtít **agenta**, například Claude.

## 1. Zkopíruj si kód

Přihlas se na GitHub, otevři stránku tohoto projektu a klikni vpravo nahoře na **Fork** →
**Create fork**. Kopie obsahuje jen kód, žádné recepty ani hesla.

## 2. Vytvoř databázi

1. V [konzoli Neonu](https://console.neon.tech) klikni na **New Project**.
2. **Project name:** třeba `recepty`.
3. **Region:** **AWS US East 1 (N. Virginia)**. Později ho změnit nejde. FastAPI Cloud svoji polohu
   neuvádí, ale podle naměřené odezvy běží právě tam a aplikace s databází mají být blízko sebe.
4. Ze služeb nech zapnutou jen **Postgres database** a klikni na **Create project**.

Neon ti může nabídnout text pro agenta („Set up Neon for this app…“). Přeskoč ho, tahle aplikace ho
nepotřebuje.

## 3. Vytvoř aplikaci

1. Ve [FastAPI Cloud](https://dashboard.fastapicloud.com) otevři svůj tým a založ novou aplikaci.
   Název si dobře vyber, vznikne z něj adresa.
2. Nech vybraný **GitHub Repository**. Až tě to vyzve, nainstaluj GitHub aplikaci FastAPI Cloud, stačí
   jí přístup k tvé kopii.
3. Vyber svoji kopii, **Root Directory** nech prázdné a klikni na **Create App**.

## 4. Propoj aplikaci s databází

1. V postranním menu týmu otevři **Integrations**, u Neonu klikni na **Connect** a potvrď přístup.
2. Otevři svoji aplikaci → **Integrations** → **Connect Integration** → Neon → **Select**.
3. Vyber projekt z kroku 2, větev `production` a databázi `neondb`. Název proměnné nech
   `DATABASE_URL`.

## 5. Nastav hesla

V aplikaci otevři **Environment Variables** a přes **Add Environment Variable** přidej postupně:

| Název | Hodnota | Povinné |
|---|---|---|
| `APP_PASSWORD` | tvoje heslo, smíš s ním všechno | ano |
| `SESSION_SECRET` | nech vygenerovat ikonou kouzelné hůlky | ano |
| `API_KEY` | nech vygenerovat hůlkou, je to klíč pro agenty | pro agenty |
| `FRIEND_PASSWORD` | heslo pro kamarády, jen čtou | ne |
| `GOOD_FRIEND_PASSWORD` | heslo pro blízké, vidí i soukromé recepty | ne |

- U každé **nejdřív zapni přepínač Secret**, potom už to nejde, a ulož ji přes **Save Only**.
- `API_KEY` si **před uložením zkopíruj** do správce hesel. Později už ho nezobrazíš.
- Hesla musí být různá a dost dlouhá, přihlašovací stránka je na internetu.

## 6. Spusť ji

Otevři **Deployments** → **Deploy latest commit**. Pokud se aplikace nasadila už sama, nasaď ji
znovu, aby si načetla databázi a hesla. Tabulky v databázi si vytvoří sama.

Potom otevři její adresu a přihlas se svým `APP_PASSWORD`. Když uvidíš **„Zatím tu žádný recept
není“**, je hotovo.

## 7. Přidej první recept

[Připoj si agenta](agenti.md) a pošli mu odkaz na recept se slovy „přidej tenhle recept do
ochutnáno“. Recepty se zakládají jen přes agenta, na webu je pak můžeš upravovat a mazat.

## Když něco nefunguje

| Co vidíš | Co s tím |
|---|---|
| „Přihlášení ještě není nastavené.“ | Chybí `APP_PASSWORD` nebo `SESSION_SECRET`. Doplň je a zvol **Save and Redeploy**. |
| Po přihlášení „Něco se nepovedlo.“ | Nejspíš chybí databáze. Na adrese `/health` má být `"database":"ok"`. Projdi krok 4 a nasaď aplikaci znovu. |
| „Tohle heslo nesedí.“ u kamaráda | Heslo není nastavené, nebo je stejné jako jiné. Stejná hesla aplikace kvůli bezpečnosti vypne. |
| „Příliš mnoho pokusů.“ | Počkej 10 minut. Kdo už je přihlášený, toho se to netýká. |
| Nasazení skončí „Verification Failed“ | Podívej se do **Runtime Logs**, poslední řádky řeknou proč. |
| První otevření trvá dlouho | To je v pořádku. Aplikace i databáze při nečinnosti usínají. |

## Dobré vědět

- **Limity zdarma:** Neon dává 1 GB, což vystačí na tisíce fotek. FastAPI Cloud dává 180 hodin běhu
  měsíčně a aplikace běží, jen když ji někdo používá. Nenastavuj proto nic, co by ji pravidelně budilo.
  Co přesně nastane po vyčerpání hodin, FastAPI Cloud neuvádí. (Stav z prosince 2026.)
- **Zálohy:** na stránce s recepty klikni vpravo nahoře na **Záloha** a stáhni si celou sbírku i
  s fotkami do jednoho souboru. Dělej to občas, Neon v plánu Free umožní vrátit se nejvýš o pár hodin
  zpět. Na stejném místě sbírku ze souboru obnovíš, i do úplně nové aplikace.
- **Aktualizace:** na GitHubu ve své kopii klikni na **Sync fork** → **Update branch**. Nová verze se
  nasadí sama a recepty zůstanou.
- **Změna hesla:** přepiš proměnnou a zvol **Save and Redeploy**. Všichni, kdo ho používali, se tím
  odhlásí. Stejně vyměníš i `API_KEY`, kdyby ho získal někdo cizí.
- **Cizí recepty:** recepty z placených kuchařek označuj jako soukromé.
- **Jiný jazyk než čeština:** texty jsou v `app/templates`, pokyny pro agenty v `app/agents.py` a
  `app/schemas.py`. Časové pásmo je v `app/recipes.py`.
