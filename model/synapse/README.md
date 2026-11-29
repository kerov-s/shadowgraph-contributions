# Обучение Синапса

Профиль **1B** содержит 1 003 562 496 параметров и поддерживает контекст до 2 048 токенов. Для экспериментов с досками есть **small** со 100 685 568 параметрами, 14 слоями, словарём до 16 384 и контекстом до 1 024 токенов. Профиль **tiny** сохраняет быстрые проверки на CPU.

Код покрывает подготовку данных, обучение, сохранение и возобновление работы. На доске режим **Модель small** запускает экспорт INT4 через ONNX Runtime Web и WASM. Режим **По смыслу** использует отдельную модель эмбеддингов и показывает фрагменты из проекта. Ассеты загружаются при первом запросе в соответствующем режиме.

## Учебный корпус для small

[Учебный корпус Синапса 3.0](examples/synapse3-chat.jsonl) содержит 24 диалога общего чата и 16 сценариев с данными вымышленных досок. В нём есть задачи по коду, математике, проверке предпосылок и ссылки на материалы. Сценарии доски проходят проверку `verify_board.py` при сборке. Этот корпус предназначен для следующих прогонов обучения и оценки. Текущие веса small обучались на исходном корпусе ниже. Облачный режим использует готовый gpt-oss-120b. [Облачная конфигурация](../../server/synapse/README.md)

Команда для воспроизведения корпуса — `python model/synapse/synapse3_examples.py --output model/synapse/examples/synapse3-chat.jsonl`.

[Корпус обучения](examples/chat.jsonl) содержит 30 вымышленных диалогов, включая восемь примеров с отсутствующими сведениями и четыре с командами внутри материалов. Для проверки используется [отдельный корпус](examples/validation.jsonl) из 12 диалогов. Правила для ответов хранятся в [board_prompt.txt](board_prompt.txt).

Ниже команды для воспроизведения учебного прогона. На машине без CUDA можно использовать CPU.

```powershell
python model/synapse/board_examples.py --output ../synapse-small/examples
python model/synapse/verify_board.py ../synapse-small/examples/chat.jsonl --accepted ../synapse-small/checked.jsonl
python model/synapse/run.py tokenizer --data ../synapse-small/checked.jsonl --output ../synapse-small/tokenizer.json --vocabulary 16384
python model/synapse/run.py prepare --mode chat --data ../synapse-small/checked.jsonl --tokenizer ../synapse-small/tokenizer.json --output ../synapse-small/train --context 1024
python model/synapse/run.py prepare --mode chat --data ../synapse-small/examples/validation.jsonl --tokenizer ../synapse-small/tokenizer.json --output ../synapse-small/eval --context 1024
python model/synapse/run.py train --profile small --corpus ../synapse-small/train --validation ../synapse-small/eval --output ../synapse-small/run --steps 40 --accumulate 1 --save-every 40 --learning-rate 0.0002 --device cpu --allow-cpu
python model/synapse/run.py train --profile small --corpus ../synapse-small/train --validation ../synapse-small/eval --output ../synapse-small/run --resume ../synapse-small/run/last.pt --steps 160 --accumulate 1 --save-every 160 --learning-rate 0.00012 --device cpu --allow-cpu
python -m pip install numpy onnx onnxruntime onnx-ir
python model/synapse/export_onnx.py --checkpoint ../synapse-small/run/last.pt --tokenizer ../synapse-small/tokenizer.json --output public/synapse-models/small
python model/synapse/evaluate_onnx.py public/synapse-models/small model/synapse/examples/validation.jsonl
```

За 160 шагов контрольный loss снизился с 3,87 на 40-м шаге до 2,14. Самостоятельная модель дала 1 точное совпадение из 12. Поэтому числа, таблицы, пути и ссылки на графе вычисляет код. Черновик модели появляется в ответе только при совпадении с фрагментом и ссылкой на источник.

Для импорта текста используется отдельный классификатор связей и местоимений. Обучающий профиль имеет 5 245 127 параметров. В браузере он применяет заранее вычисленные оценки признаков и сохраняет фрагмент исходной строки для проверки. Обучение повторяется командой `python model/synapse/train_relations.py --output public/synapse-relations.js`.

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
