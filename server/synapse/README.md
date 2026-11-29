# Общий чат Синапса 3.0

GitHub Pages открывает интерфейс. Запросы общего чата обрабатывает отдельный Cloudflare Worker. Он использует Workers AI и дневную квоту аккаунта. На бесплатном плане сервис прекращает выдачу ответов после исчерпания квоты.

1. Войдите в Cloudflare под аккаунтом проекта с бесплатным планом. В этой папке выполните `npx wrangler deploy`. Перед повторным развёртыванием проверьте, что `name` не совпадает с чужим Worker в вашем аккаунте.
2. Из корня SHADOWGRAPH выполните `node scripts/configure-synapse-cloud.cjs https://АДРЕС-ВЫПУСКА.workers.dev/chat`. Команда установит адрес и разрешит его в политике браузера для обеих точек входа.
3. Опубликуйте обновление GitHub Pages. Откройте доску, включите «Общий чат» и задайте обычный вопрос. `node scripts/configure-synapse-cloud.cjs --off` отключает облачный чат при следующей публикации.

Работа с карточками, файлами и расчётами идёт внутри браузера. При включённом общем чате в Worker передаются текст вопроса и до четырёх последних пар реплик этого чата. Ключи доступа, карточки и файлы автоматически не передаются. Ollama обслуживает локальный предпросмотр.

Модель Cloudflare задаётся через `SYNAPSE_MODEL`. По умолчанию используется gpt-oss-120b с 116,8 млрд параметров. Это готовая модель для общего чата. Worker ограничивает частоту запросов и объём текста. [Карточка модели OpenAI](https://deploymentsafety.openai.com/gpt-oss/architecture) · [gpt-oss-120b в Workers AI](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/)

[Документация Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/) · [Квоты и стоимость](https://developers.cloudflare.com/workers-ai/platform/pricing/)

## Поиск в интернете

Без Worker Синапс ищет статьи в Wikipedia и библиографические записи в Crossref. Для поиска по широкому индексу сайтов настройте облачный адрес по инструкции выше, затем добавьте ключ Brave Search в секреты Worker.

```powershell
npx wrangler secret put BRAVE_SEARCH_API_KEY
npx wrangler deploy
```

Режим «Интернет» отправляет запрос на `/search` того же Worker. Worker передаёт Brave текст запроса и возвращает до семи результатов. При отсутствии ключа, сбое или исчерпании квоты Синапс переключается на открытые источники. [Настройка ключа Brave Search](https://api-dashboard.search.brave.com/documentation/guides/authentication)
