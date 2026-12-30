# diploma-work

Код до магістерської роботи «Інтелектуальна система рекомендацій для підвищення ефективності тендерних процедур на основі відкритих даних сервісу Прозоро».

Система порівнює тендер замовника з успішними тендерами схожої категорії та ціни і радить, що в ньому змінити, щоб прийшло більше учасників. Зараз готові база даних і збирач тендерів.

## Що потрібно

- Python 3.11 або новіший
- Docker (на Windows і macOS це Docker Desktop)

## Встановлення

Windows (PowerShell):

```powershell
git clone https://github.com/Yatsev/diploma-work.git
cd diploma-work
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
```

Якщо PowerShell забороняє запуск `Activate.ps1`, спершу виконайте `Set-ExecutionPolicy -Scope Process RemoteSigned`.

Linux або macOS:

```bash
git clone https://github.com/Yatsev/diploma-work.git
cd diploma-work
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Відкрийте `.env` і змініть `POSTGRES_PASSWORD` до першого запуску бази: пізніше зміна в цьому файлі вже не змінить пароль у самій базі. Далі запустіть базу і створіть таблиці:

```bash
docker compose up -d --wait
tender-advisor migrate
```

## Збір даних

Спершу пробний запуск на кількох сторінках стрічки:

```bash
tender-advisor collect --max-pages 5 --limit 500
tender-advisor status
```

Повний збір за останні два роки:

```bash
tender-advisor collect
```

Орієнтовна оцінка за пробним збором 300 тендерів і вибіркою стрічки: близько 600 тисяч тендерів, 35–45 ГБ на диску, приблизно доба роботи. Збір можна зупинити (Ctrl+C) і запустити знову тією ж командою: він продовжить з того самого місця. Після завершення та сама команда довантажує лише нові та змінені тендери. Параметр `--since` діє тільки для першого запуску, поки позицію у стрічці ще не збережено.

Збір має два етапи. Спочатку програма проходить стрічку змін Прозорро і ставить у чергу `feed_item` потрібні тендери. Потім завантажує кожен тендер з черги і розкладає його по таблицях. Швидкість задають `PROZORRO_CONCURRENCY` і `PROZORRO_MAX_RPS` у `.env`.

## Які тендери збираються

| Умова | Значення |
|---|---|
| Відкриті торги | `aboveThreshold`, `aboveThresholdUA`, `aboveThresholdEU`, `openTendering` (новий Закон 4888-IX) |
| Спрощені закупівлі | `belowThreshold` |
| Статус | `complete` (завершено) або `unsuccessful` (не відбувся) |

Стрічка впорядкована за датою останньої зміни, тому до бази потрапляють і тендери, які створено раніше, ніж два роки тому, але змінено пізніше. Для аналізу їх відсіюють за `tender.date_created`.

## Таблиці

| Таблиця | Вміст |
|---|---|
| `tender` | умови тендера, замовник, кількість поданих пропозицій, чи є договір |
| `lot` | лоти з кількістю пропозицій на кожен |
| `item` | предмети закупівлі з кодами CPV |
| `document` | назва, тип і формат документів, без самих файлів |
| `tender_raw` | повна відповідь API |
| `feed_item`, `feed_cursor` | черга і позиція у стрічці |

Поле `bids_count` рахує подані пропозиції без чернеток, відкликаних (`deleted`) і недійсних (`invalid`).

## Тести

Для тестів із базою потрібна окрема база, бо вони її очищають. Назва має закінчуватися на `_test`.

```bash
docker compose exec db createdb -U tenders tenders_test
```

```powershell
$env:TEST_DSN = "postgresql://tenders:ВАШ_ПАРОЛЬ@127.0.0.1:5432/tenders_test"
pytest
```

Без `TEST_DSN` виконуються лише тести, яким база не потрібна.
