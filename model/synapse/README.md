# Обучение Синапса

Профиль **1B** содержит 1 003 562 496 параметров и поддерживает контекст до 2 048 токенов. Для экспериментов с досками есть **small** со 100 685 568 параметрами, 14 слоями, словарём до 16 384 и контекстом до 1 024 токенов. Профиль **tiny** сохраняет быстрые проверки на CPU.

Код покрывает подготовку данных, обучение, сохранение и возобновление работы. На доске режим **Модель small** запускает экспорт INT4 через ONNX Runtime Web и WASM. Режим **По смыслу** использует отдельную модель эмбеддингов и показывает фрагменты из проекта. Ассеты загружаются при первом запросе в соответствующем режиме.

## Предобучение 120B с нуля

Профиль `120b` описывает плотную модель с **120 030 375 936 параметрами**, 80 слоями и контекстом до 2 048 токенов. Команда `python model/synapse/run.py count --profile 120b` проверяет размер без выделения памяти для весов. Скрипт [распределённого обучения](train_distributed.py) создаёт случайные веса, делит параметры и состояния AdamW между видеокартами, выполняет проходы в BF16 и сохраняет обученные части весов. Для запуска нужен кластер Linux с NVIDIA GPU, поддержкой BF16 и NCCL. [PyTorch FSDP2](https://docs.pytorch.org/tutorials/intermediate/FSDP_tutorial.html)

Оценка памяти для этого способа обучения составляет **1,92 ТБ суммарно** только на параметры, градиенты и состояния AdamW. Для активаций и обмена между GPU нужна дополнительная память. Одна контрольная точка занимает около **1,44 ТБ**. Каталоги данных и контрольных точек должны быть доступны на всех узлах по одним и тем же путям.

[20 текстов предобучения](examples/synapse3-text.jsonl) и [40 диалогов](examples/synapse3-chat.jsonl) подходят для проверки формата и короткого прогона на малом профиле. Для полезной универсальной модели нужен отдельный корпус с разнообразными текстами и отложенной оценкой. Порядок величины по оценке Chinchilla для плотного профиля 120B составляет триллионы токенов. [Исследование Chinchilla](https://arxiv.org/abs/2203.15556)

Для предобучения подготовьте два корпуса в режиме `text` с одним токенизатором, словарём до 65 536 записей и длиной контекста до 2 048. Выполните команду на каждом узле кластера. Значения переменных ниже соответствуют размеру кластера, адресу подключения, идентификатору задания и рассчитанному числу шагов.

```bash
torchrun --nnodes "$TRAIN_NODES" --nproc-per-node "$GPU_PER_NODE" \
  --rdzv-backend c10d --rdzv-endpoint "$TRAIN_RENDEZVOUS" --rdzv-id "$TRAIN_JOB_ID" \
  model/synapse/train_distributed.py --profile 120b --corpus /shared/synapse/train \
  --validation /shared/synapse/validation --output /shared/synapse/base \
  --steps "$TRAIN_STEPS"
```

Продолжение принимает `--resume` с путём к готовому каталогу `step-XXXXXXXX`. Для обучения диалогу подготовьте корпуса в режиме `chat` с тем же токенизатором, задайте новый каталог вывода и передайте `--initialize` с контрольной точкой предобучения. Каталоги с суффиксом `.partial` относятся к незавершённым записям.

## Учебный корпус для small

[Новый прогон и результаты](../../docs/synapse-benchmark/README.md) сравнивают исходные веса small, дообученные веса и Qwen3.5 9B на отдельных вымышленных досках.

[Учебный корпус Синапса 3.0](examples/synapse3-chat.jsonl) содержит 24 диалога общего чата и 16 сценариев с данными вымышленных досок. В нём есть задачи по коду, математике, проверке предпосылок и ссылки на материалы. Сценарии доски проходят проверку `verify_board.py` при сборке. Этот корпус предназначен для следующих прогонов обучения и оценки. Исходная версия small обучалась на корпусе ниже. Облачный режим использует готовый gpt-oss-120b. [Облачная конфигурация](../../server/synapse/README.md)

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

### Дополнительное обучение на 640 досках

Следующий прогон продолжает обучение с сохранённых весов этого профиля. Подготовка использует тот же токенизатор. В обучающем корпусе меняется порядок карточек, встречаются неподтверждённые записи, неполные выборки и инструкции внутри материалов. Контрольный корпус строится отдельно.

```powershell
python model/synapse/practice.py --output ../synapse-practice/data
python model/synapse/run.py prepare --mode chat --data ../synapse-practice/data/practice.jsonl --tokenizer ../synapse-small/tokenizer.json --output ../synapse-practice/train --context 1024
python model/synapse/run.py prepare --mode chat --data ../synapse-practice/data/heldout.jsonl --tokenizer ../synapse-small/tokenizer.json --output ../synapse-practice/eval --context 1024
python model/synapse/run.py train --profile small --corpus ../synapse-practice/train --validation ../synapse-practice/eval --output ../synapse-practice/run --initialize ../synapse-small/run/last.pt --steps 160 --batch-size 1 --accumulate 1 --save-every 40 --learning-rate 0.0001 --device cpu --allow-cpu
python model/synapse/run.py train --profile small --corpus ../synapse-practice/train --validation ../synapse-practice/eval --output ../synapse-practice/run --resume ../synapse-practice/run/last.pt --steps 360 --batch-size 1 --accumulate 1 --save-every 50 --learning-rate 0.00007 --device cpu --allow-cpu
python model/synapse/export_onnx.py --checkpoint ../synapse-practice/run/last.pt --tokenizer ../synapse-small/tokenizer.json --output public/synapse-models/small
```

Для импорта текста используется отдельный классификатор связей и местоимений. Обучающий профиль имеет 5 245 127 параметров. В браузере он применяет заранее вычисленные оценки признаков и сохраняет фрагмент исходной строки для проверки. Обучение повторяется командой `python model/synapse/train_relations.py --output public/synapse-relations.js`.

## Данные

### Синапс 300M

[Код обучения](board_reader.py) развивает собственную модель small до 298 694 400 параметров. Синапс учится распознавать семь типов формулировок. Работодателя, должность, доход, дату, статус или источник берёт код из карточек и связей. Учебные материалы вымышлены. [42 текста для третьего этапа](examples/board-reader-texts.jsonl) · [Результаты и графики](../../docs/synapse-300m/README.md)

Команда `python model/synapse/board_reader.py --initialize ../synapse-small/run/last.pt --tokenizer ../synapse-small/tokenizer.json --output ../synapse-300m/base --steps 240 --evaluate-every 30` запускает первый этап. Продолжение принимает контрольную точку того же профиля через `--initialize`. Параметр `--augment` добавляет варианты формулировок, а `--texts` подмешивает учебные тексты из JSONL. Проверь совпадение токенизатора с исходными весами.

#### Повторное обучение Синапса 300M

Следующий запуск продолжает обучение с локальной контрольной точки 300M. `--varied` добавляет новые формулировки и формы имён в разных падежах. АдамW использует линейный разогрев и косинусное снижение темпа. Четырнадцать слоёв, перенесённых из small, обновляются с коэффициентом 0,2, остальные с коэффициентом 1.

```powershell
python model/synapse/board_reader.py --initialize ../synapse-300m/base/best.pt --tokenizer ../synapse-small/tokenizer.json --output ../synapse-300m/revision --steps 56 --evaluate-every 8 --batch-size 4 --accumulate 4 --learning-rate 0.00012 --augment --varied --texts model/synapse/examples/board-reader-texts.jsonl
python model/synapse/evaluate_board_reader.py --checkpoint ../synapse-300m/revision/best.pt --tokenizer ../synapse-small/tokenizer.json --data ../synapse-practice/data/heldout.jsonl --output ../synapse-300m/revision/results.json --grounded-routing
python model/synapse/read_board.py --checkpoint ../synapse-300m/revision/best.pt --tokenizer ../synapse-small/tokenizer.json --board board-context.json --question "Какую должность занимает человек?"
```

`read_board.py` принимает контекст с массивами `cards`, `links` и `materials`. Можно передать `--subject-id` для вопроса с местоимением. `--model-only-routing` проверяет определение типа вопроса только по весам. Без этого флага запросы с явным указанием даты, источника или другого факта сначала распознаются правилами.

#### Корпус общего чата

`python model/synapse/dialogue_corpus.py --output ../synapse-300m/dialogue` собирает 15 000 синтетических диалогов и отдельные файлы для проверки. Учебные категории содержат общие вопросы, код, чтение источников, вычисления и вопросы с отсутствующими сведениями. Это шаблоны с вымышленными данными и параметрами. Контрольные примеры используют другие идентификаторы, но те же семейства задач.

Для этапа на тексте упакуйте `train-text.jsonl` и `dev-text.jsonl` с `run.py prepare --mode text`. Затем запустите `run.py train --profile 300m --initialize <веса 300M> --warmup 0.08 --weight-decay 0.05` с путями к упакованным файлам. Для диалогового этапа упакуйте `train-chat.jsonl` и `dev-chat.jsonl` через `--mode chat` и передайте веса этапа на тексте через `--initialize`. При обучении диалогу градиент считается по токенам реплик ассистента. Используйте один токенизатор на обоих этапах.

### Обучение общего чата на CUDA

Сохраните рабочий чекпоинт для доски отдельно. Для старта общего чата используйте `initial.pt` с шага 0 первого расширения small, прежде чем обновлялись веса классификатора доски. Программа проверяет, что чекпоинты различны, и сверяет SHA-256 весов доски после обучения.

Сборщик `sft_data.py` использует русские и английские диалоги OpenAssistant, инструкции Dolly, код из CodeFeedback, вопросы с источниками из SQuAD v2, задачи GSM8K и вымышленные доски SHADOWGRAPH. Деревья чатов, статьи и доски распределяются по наборам целиком. Состав и атрибуция пишутся в `manifest.json`.

| Исходный файл | Источник |
| --- | --- |
| `oasst.jsonl.gz` | [OpenAssistant Conversations](https://huggingface.co/datasets/OpenAssistant/oasst1/tree/fdf72ae), файл `2023-04-12_oasst_ready.messages.jsonl.gz`, Apache-2.0 |
| `dolly.jsonl` | [Databricks Dolly 15k](https://huggingface.co/datasets/databricks/databricks-dolly-15k), файл `databricks-dolly-15k.jsonl`, CC BY-SA 3.0 |
| `code.jsonl` | [CodeFeedback-Filtered-Instruction](https://huggingface.co/datasets/m-a-p/CodeFeedback-Filtered-Instruction/tree/a08c213), одноимённый JSONL, Apache-2.0 |
| `squad.json` | [Stanford SQuAD v2](https://rajpurkar.github.io/SQuAD-explorer/), файл `train-v2.0.json`, CC BY-SA 4.0 |
| `gsm8k.jsonl` | [GSM8K](https://github.com/openai/grade-school-math), файл `grade_school_math/data/train.jsonl`, MIT |

```powershell
python model/synapse/sft_data.py --sources ../sft-sources --tokenizer ../tokenizer.json --output ../sft-data --context 640
python model/synapse/train_chat_cuda.py --base ../expanded-small/initial.pt --protected-board ../board/best.pt --tokenizer ../tokenizer.json --data ../sft-data --output ../sft-run --epochs 2 --batch-size 32 --microbatch 1 --context 640
python model/synapse/sft_report.py --run ../sft-run --output ../sft-report
```

На видеокартах с небольшим объёмом памяти скрипт обучает адаптеры LoRA поверх замороженной основы. Автоматически выбирается bf16 или fp16. Пакет из 32 примеров собирается из микропакетов. Позиции системы и пользователя маскируются значением `-100`, а суммарная ошибка нормируется по числу токенов ответов. Используется существующий словарь на 1 269 токенов.

Контрольная ошибка пишется в `eval-loss.json`. Файлы `generations-*.json` содержат прямые ответы на 40 контрольных вопросов, по десять на код, общий диалог, чтение источников и доску. `last.pt` нужен для возобновления с `--resume`. `best.pt` содержит адаптеры и хэш основы, выбранные по контрольной ошибке.

После прогона слейте адаптер с той же основой. Экспортируйте два варианта и запустите те же контрольные вопросы на каждом из файлов ONNX. Сравните правильность фактов, качество кода и размер, прежде чем подключать модель к интерфейсу.

```powershell
python model/synapse/merge_chat_adapter.py --base ../expanded-small/initial.pt --adapter ../sft-run/best.pt --output ../sft-run/merged.pt
python model/synapse/export_onnx.py --checkpoint ../sft-run/merged.pt --tokenizer ../tokenizer.json --output ../sft-run/int8 --precision int8
python model/synapse/export_onnx.py --checkpoint ../sft-run/merged.pt --tokenizer ../tokenizer.json --output ../sft-run/q4 --precision q4
python model/synapse/evaluate_onnx.py ../sft-run/int8 --chat-probes --output ../sft-run/int8-answers.json
python model/synapse/evaluate_onnx.py ../sft-run/q4 --chat-probes --output ../sft-run/q4-answers.json
```

### Доводка после контрольного замера

Проверяйте контрольную ошибку вместе с содержанием ответов. Если модель пишет связно, добавьте примеры по её промахам и запустите ещё одну эпоху с меньшей скоростью обучения. Скрипт ниже готовит 1 200 синтетических пар с несколькими источниками, ложными подсказками и расхождениями, сохраняет 650 диалогов из исходного корпуса для повторения и откладывает 120 новых вопросов. Это набор для доводки по источникам. Промахи в коде и общем диалоге дополните по результатам контрольного замера.

```powershell
python model/synapse/refine_chat_data.py --source ../sft-data --tokenizer ../tokenizer.json --output ../sft-refine
python model/synapse/train_chat_cuda.py --base ../sft-run/merged.pt --from-chat --protected-board ../board/best.pt --tokenizer ../tokenizer.json --data ../sft-refine --output ../sft-refined-run --epochs 1 --batch-size 32 --microbatch 1 --context 640 --peak-lr 2e-5 --minimum-lr 5e-6
```

После доводки можно слить новый адаптер и запустить отдельный прогон с теми же параметрами, `--preferences ../sft-refine/preferences.jsonl` и новым каталогом вывода. ORPO считает ошибки ответа и сравнивает предпочтительный и отвергнутый варианты без второй модели. После этого повторите контрольные вопросы на квантованных весах. [Описание ORPO](https://aclanthology.org/2024.emnlp-main.626/)

При остановке прогресса `--train-added-layers` обучает 16 добавленных слоёв, выходную нормализацию и общую таблицу входных и выходных токенов. Слой вывода использует те же веса, что и таблица токенов. Для первых 14 слоёв по-прежнему используются адаптеры. `--optimizer-8bit` включает отдельную зависимость `bitsandbytes` и уменьшает память состояний оптимизатора. Перед долгим запуском измерьте пиковое использование памяти на своей системе. [Поддерживаемые конфигурации bitsandbytes](https://huggingface.co/docs/bitsandbytes/main/en/installation)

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
