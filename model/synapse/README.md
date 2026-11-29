# Синапс 1B

Самостоятельная языковая модель с **1 003 562 496 параметрами**. Использует 24 слоя трансформера, внимание с общими ключами и значениями, словарь до 32 768 токенов и контекст до 2 048 токенов. Обучение начинается со случайных весов и собственным токенизатором.

Код покрывает подготовку данных, предобучение, обучение на диалогах, сохранение и возобновление работы, а также генерацию ответа из обученного файла. Браузерный Синапс и этот запуск через Python пока работают отдельно.

## Данные

Храните учебные файлы JSONL в UTF-8 в отдельной папке рядом с репозиторием, например `../synapse-training/`. Для предобучения каждая строка содержит текст. Для обучения диалогу используйте пары реплик. Первой репликой может быть необязательная роль `system`.

```json
{"text":"В отчёте перечислены три источника информации."}
{"messages":[{"role":"user","content":"Сколько источников перечислено в отчёте?"},{"role":"assistant","content":"В отчёте перечислены три источника."}]}
```

Сохраните эти форматы в отдельных файлах. Для оценки отложите вопросы, отсутствующие в обучении. Для широкой модели нужны разнообразные тексты и диалоги, включая русский язык, математику и код. Размер модели сам по себе не определяет точность её ответов.

## Запуск

Установите PyTorch с поддержкой CUDA по инструкции для своей платформы. Маленький профиль `tiny` подходит для проверки на CPU. [Инструкция PyTorch](https://pytorch.org/get-started/locally/)

```powershell
python -m pip install -r model/synapse/requirements.txt
python model/synapse/run.py count
python model/synapse/run.py tokenizer --data ../synapse-training/text.jsonl ../synapse-training/chat.jsonl --output ../synapse-training/tokenizer.json
python model/synapse/run.py prepare --mode text --data ../synapse-training/text.jsonl --tokenizer ../synapse-training/tokenizer.json --output ../synapse-training/text
python model/synapse/run.py prepare --mode chat --data ../synapse-training/chat.jsonl --tokenizer ../synapse-training/tokenizer.json --output ../synapse-training/chat
```

Выберите число шагов и размер пакета под объём данных и память. Ниже пример параметров запуска на CUDA.

```powershell
python model/synapse/run.py train --profile 1b --corpus ../synapse-training/text --output ../synapse-training/base --device cuda --steps 10000
python model/synapse/run.py train --profile 1b --corpus ../synapse-training/chat --output ../synapse-training/assistant --device cuda --steps 2000 --learning-rate 0.0001 --initialize ../synapse-training/base/last.pt
python model/synapse/run.py chat --checkpoint ../synapse-training/assistant/last.pt --tokenizer ../synapse-training/tokenizer.json --question "Объясни, зачем нужны контрольные данные"
```

При возобновлении используйте `--resume путь/к/last.pt` с тем же корпусом, профилем и каталогом. В `--steps` указывайте итоговое число шагов. Для контрольного корпуса передайте `--validation` и подготовьте его с тем же токенизатором, форматом и длиной контекста.

Для короткой проверки поставьте `--vocabulary 768` при подготовке токенизатора, `--context 96` при упаковке и `--profile tiny --device cpu --accumulate 1` при обучении. У маленького профиля ограничен контекст, поэтому при генерации задайте `--max-tokens 12`.

## Сравнительный тест

С запущенной Ollama и установленной Qwen3.5 9B выполните из корня проекта `node scripts/benchmark-synapse.cjs`. Скрипт задаёт одинаковые вопросы о вымышленной доске напрямую Qwen и Синапсу из SHADOWGRAPH. В JSON-результате сохраняются ответы, оценки и время обработки. Для сравнения маленькой самостоятельной модели на общих вопросах передайте `--tiny-checkpoint` и `--tiny-tokenizer` с путями к её обученным весам и токенизатору. Отдельно сохраняются ответы Tiny с локальными инструментами и ответы только модели.

`--qwen-only` позволяет сначала получить ответы Qwen. Для следующего прогона укажите сохранённый JSON через `--reuse-qwen`, чтобы повторить проверки Синапса и использовать те же ответы Qwen для сравнения.

## Маленькая разговорная модель

Команда `python model/synapse/tiny_examples.py ../synapse-training/tiny` создаёт 60 простых диалогов и текст для предобучения. Для повторения локального прогона подготовьте словарь из 768 токенов и корпус с длиной контекста 128. Обучайте профиль `tiny` с `--batch-size 4 --accumulate 1 --learning-rate 0.001`, сначала 125 шагов на тексте, затем 450 шагов на диалогах с `--initialize`.

Команда `chat` сначала проверяет, подходит ли вопрос под точный расчёт, календарь или встроенный справочник столиц. Для проверки только обученных весов добавьте `--raw`.
