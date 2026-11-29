(() => {
  'use strict';

  let disposeCurrent;
  function unmount() {
    disposeCurrent?.();
    disposeCurrent = undefined;
  }

  function appendAnswer(container, answer, engine) {
    function prose(text) {
      const lines = text.trim().split(/\r?\n/u);
      let start = 0;
      function paragraph(end) {
        const content = lines.slice(start, end).join('\n').trim();
        if (content) container.append(Object.assign(document.createElement('p'), {textContent:content}));
      }
      for (let index = 0; index < lines.length; index++) {
        const data = engine?.markdownTableAt(lines, index);
        if (!data) continue;
        paragraph(index);
        const region = document.createElement('div'), table = document.createElement('table');
        region.className = 'idle-table762';
        region.tabIndex = 0;
        region.setAttribute('role', 'region');
        region.setAttribute('aria-label', 'Таблица в ответе Синапса');
        const headings = table.createTHead().insertRow();
        for (const heading of data.headings) {
          headings.append(Object.assign(document.createElement('th'), {scope:'col',textContent:heading}));
        }
        const body = table.createTBody();
        for (const values of data.rows) {
          const row = body.insertRow();
          for (const value of values) row.insertCell().textContent = value;
        }
        region.append(table);
        container.append(region);
        start = data.next;
        index = start - 1;
      }
      paragraph(lines.length);
    }
    const blocks = answer.split(/\u0060{3}([a-z0-9_+#.-]*)[ \t]*\r?\n([\s\S]*?)(?:\r?\n[ \t]*\u0060{3}|$)/gi);
    for (let index = 0; index < blocks.length; index += 3) {
      prose(blocks[index]);
      if (index + 2 >= blocks.length) continue;
      if (/^(?:md|markdown)$/i.test(blocks[index + 1])) {
        prose(blocks[index + 2]);
      } else {
        const pre = document.createElement('pre'), code = document.createElement('code');
        code.textContent = blocks[index + 2];
        pre.append(code);
        container.append(pre);
      }
    }
  }

  function mount(host, store) {
    unmount();
    const engine = window.ShadowSynapse;
    const local = /^(localhost|127\.0\.0\.1)$/u.test(location.hostname);
    const endpoint = local ? '' : document.querySelector('meta[name="synapse-cloud-chat"]')?.content;
    host.innerHTML = `
      <aside class="idle-rail762" id="idleRail762" aria-label="Список чатов">
        <div class="idle-brand762"><span aria-hidden="true">›_</span>IDLE
          <button type="button" class="idle-close762" aria-label="Скрыть меню чатов">×</button>
        </div>
        <button type="button" class="idle-new762" disabled><span aria-hidden="true">＋</span>Новый чат</button>
        <label class="idle-search762"><span aria-hidden="true">⌕</span><input type="search" placeholder="Найти чат" aria-label="Найти чат"></label>
        <div class="idle-list762"></div>
      </aside>
      <button type="button" class="idle-overlay762" tabindex="-1" aria-label="Закрыть меню чатов"></button>
      <section class="idle-stage762" aria-label="Диалог с Синапсом">
        <header class="idle-bar762">
          <button type="button" class="idle-menu762" aria-controls="idleRail762" aria-label="Меню чатов">☰</button>
          <h1>Новый чат</h1>
          <button type="button" class="idle-exit762">← SHADOWGRAPH</button>
        </header>
        <div class="idle-messages762"></div>
        <form class="idle-compose762">
          <div class="idle-input762">
            <textarea rows="1" maxlength="600" placeholder="Написать Синапсу…" aria-label="Сообщение Синапсу" required disabled></textarea>
            <button type="submit" class="idle-send762" disabled>Отправить</button>
          </div>
          <p class="idle-status762" role="status"></p>
          <p class="idle-privacy762"></p>
        </form>
      </section>`;
    const get = selector => host.querySelector(selector);
    const rail = get('.idle-rail762'), menu = get('.idle-menu762'), stage = get('.idle-stage762');
    const closeMenu = get('.idle-close762');
    const list = get('.idle-list762'), messages = get('.idle-messages762'), form = get('form');
    const title = get('h1'), input = get('textarea'), search = get('input'), send = get('.idle-send762');
    const status = get('.idle-status762'), newChat = get('.idle-new762');
    const mobile = matchMedia('(max-width:800px)');
    const drafts = new Map(), requests = new Map();
    let chats = [], activeId = '', closed = false, ready = false, storageError = '';
    get('.idle-privacy762').textContent = endpoint
      ? 'История в профиле. Запрос и последние реплики передаются облачной модели.'
      : 'История чатов хранится в профиле на этом устройстве.';

    function syncMenu() {
      const open = mobile.matches ? host.classList.contains('idle-mobile-open762') : !host.classList.contains('idle-collapsed762');
      menu.setAttribute('aria-expanded', String(open));
      rail.inert = !open;
      stage.inert = mobile.matches && open;
    }
    function toggleMenu() {
      host.classList.toggle(mobile.matches ? 'idle-mobile-open762' : 'idle-collapsed762');
      syncMenu();
      if (mobile.matches) (rail.inert ? menu : closeMenu).focus();
    }
    menu.onclick = closeMenu.onclick = get('.idle-overlay762').onclick = toggleMenu;
    host.onkeydown = event => {
      if (event.key === 'Escape' && mobile.matches && !rail.inert) toggleMenu();
    };
    const onResize = () => {host.classList.remove('idle-mobile-open762');syncMenu();};
    mobile.addEventListener('change', onResize);
    syncMenu();
    get('.idle-exit762').onclick = store.leave;

    const labelFor = chat => chat.turns[0]?.question.trim().replace(/\s+/gu,' ').slice(0,90) || 'Новый чат';
    const current = () => chats.find(chat => chat.id === activeId);
    const byTime = (first,second) => second.updated - first.updated;
    const ordered = () => chats.slice().sort(byTime);

    function showList() {
      const query = search.value.trim().toLocaleLowerCase();
      const items = ordered().filter(chat => labelFor(chat).toLocaleLowerCase().includes(query));
      list.replaceChildren();
      if (query && !items.length) {
        list.append(Object.assign(document.createElement('p'), {textContent:'Чаты не найдены.'}));
        return;
      }
      for (const [pinned, heading] of [[true,'Закреплённые'],[false,'Недавние']]) {
        list.append(Object.assign(document.createElement('h2'), {textContent:heading}));
        for (const chat of items.filter(item => item.pinned === pinned)) {
          const row = document.createElement('div'), open = document.createElement('button'), pin = document.createElement('button');
          row.className = 'idle-row762';
          open.type = pin.type = 'button';
          open.title = open.textContent = labelFor(chat);
          if (chat.id === activeId) open.setAttribute('aria-current','true');
          open.onclick = () => selectChat(chat.id);
          pin.className = 'idle-pin762';
          pin.textContent = chat.pinned ? '◆' : '◇';
          pin.setAttribute('aria-pressed', String(chat.pinned));
          pin.setAttribute('aria-label', (chat.pinned ? 'Открепить чат «' : 'Закрепить чат «') + labelFor(chat) + '»');
          pin.title = chat.pinned ? 'Открепить' : 'Закрепить';
          pin.dataset.chatId762 = chat.id;
          pin.onclick = () => {
            chat.pinned = !chat.pinned;
            const hadFocus = document.activeElement === pin;
            showList();
            if (hadFocus) get('[data-chat-id762="'+CSS.escape(chat.id)+'"]')?.focus();
            save(chat,{pinned:chat.pinned});
          };
          row.append(open, pin);
          list.append(row);
        }
      }
      if (!items.length) list.append(Object.assign(document.createElement('p'), {textContent:'Первый диалог появится здесь после отправки сообщения.'}));
    }

    function showConversation(scroll = false) {
      const chat = current();
      const pending = requests.get(activeId);
      title.textContent = chat ? labelFor(chat) : 'Новый чат';
      status.textContent = storageError || (pending ? 'Синапс готовит ответ…' : ready ? '' : 'Открываю историю…');
      send.disabled = !ready || !!pending || !input.value.trim();
      messages.replaceChildren();
      if (!chat) {
        const empty = document.createElement('div');
        empty.className = 'idle-empty762';
        empty.innerHTML = '<h2>Диалог с Синапсом</h2><p>Задай вопрос, попроси разобрать текст или собрать черновик.</p>';
        messages.append(empty);
        return;
      }
      const log = document.createElement('div');
      log.className = 'idle-log762';
      for (const turn of chat.turns) {
        const entry = document.createElement('article'), question = document.createElement('p'), reply = document.createElement('div');
        entry.className = 'idle-turn762';
        question.className = 'idle-question762';
        question.textContent = turn.question;
        reply.className = 'idle-reply762';
        reply.append(Object.assign(document.createElement('b'), {textContent:'Синапс'}));
        if (turn.answer) appendAnswer(reply, turn.answer, engine);
        else if (pending?.turn === turn) {
          reply.append(Object.assign(document.createElement('p'), {className:'idle-draft762',textContent:pending.text || 'Готовлю ответ…'}));
        }
        else {
          reply.append(Object.assign(document.createElement('p'), {textContent:turn.error || 'Ответ прерван.'}));
          const retry = Object.assign(document.createElement('button'), {type:'button',textContent:'Повторить',disabled:!!pending});
          retry.onclick = () => replyTo(chat, turn);
          reply.append(retry);
        }
        entry.append(question, reply);
        log.append(entry);
      }
      messages.append(log);
      if (scroll) messages.scrollTop = messages.scrollHeight;
    }
    function selectChat(id) {
      drafts.set(activeId, input.value);
      activeId = id;
      input.value = drafts.get(id) || '';
      showList();
      showConversation(true);
      if (mobile.matches && !rail.inert) toggleMenu();
      input.focus({preventScroll:true});
    }
    async function save(chat,change) {
      try {
        await store.save(structuredClone({id:chat.id,updated:chat.updated,...change}));
      } catch {
        if (!closed) {
          storageError = 'Не удалось сохранить историю в профиле.';
          status.textContent = storageError;
        }
      }
    }
    async function replyTo(chat, turn) {
      if (closed || requests.has(chat.id)) return;
      const controller = new AbortController(), pending = {controller,turn,text:''};
      requests.set(chat.id, pending);
      if (chat.id === activeId) showConversation(true);
      const history = chat.turns.slice(0, chat.turns.indexOf(turn)).filter(item => item.answer).slice(-2)
        .flatMap(item => [{role:'user',content:item.question},{role:'assistant',content:item.answer.slice(0,900)}]);
      const timer = setTimeout(() => controller.abort(), local ? 240000 : 60000);
      try {
        if (!engine) throw Error('Синапс не загрузился. Обнови страницу.');
        const quick = engine.quickReply(turn.question);
        if (quick) turn.answer = [quick.title,...quick.text].join('\n\n');
        else if (local) {
          turn.answer = await engine.generalReply(turn.question, history, controller.signal, engine.isCodeQuestion(turn.question), null, text => {
            pending.text = text;
            if (closed || activeId !== chat.id) return;
            const draft = get('.idle-draft762');
            if (!draft) return;
            const atEnd = messages.scrollHeight - messages.clientHeight - messages.scrollTop <= 40;
            draft.textContent = text;
            if (atEnd) messages.scrollTop = messages.scrollHeight;
          });
        } else if (endpoint) turn.answer = (await engine.cloudReply(endpoint, turn.question, history, controller.signal)).answer;
        else throw Error('Общая модель на этом сайте пока не подключена. Здесь доступны встроенные ответы Синапса.');
      } catch (error) {
        turn.error = controller.signal.aborted ? 'Синапс не успел ответить.' : error.rateLimited ? error.message
          : local ? 'Локальная модель недоступна. Проверь, что Ollama запущена, и повтори.' : error.message;
      } finally {
        clearTimeout(timer);
        requests.delete(chat.id);
        if (!closed) {
          chat.updated = Date.now();
          save(chat,{turn});
          showList();
          if (activeId === chat.id) showConversation(true);
        }
      }
    }
    form.onsubmit = event => {
      event.preventDefault();
      const question = input.value.trim();
      if (!ready || !question || requests.has(activeId)) return;
      let chat = current();
      if (!chat) {
        chat = {id:crypto.randomUUID(),updated:Date.now(),pinned:false,turns:[]};
        chats.push(chat);
        drafts.delete('');
        activeId = chat.id;
        search.value = '';
      }
      const turn = {id:crypto.randomUUID(),question};
      chat.turns.push(turn);
      chat.updated = Date.now();
      input.value = '';
      save(chat,{turn});
      showList();
      replyTo(chat,turn);
    };
    input.oninput = () => {send.disabled = !ready || requests.has(activeId) || !input.value.trim();};
    input.onkeydown = event => {
      if (event.key !== 'Enter' || event.shiftKey || event.isComposing || send.disabled) return;
      event.preventDefault();
      form.requestSubmit();
    };
    search.oninput = showList;
    newChat.onclick = () => {search.value = '';selectChat('');};
    disposeCurrent = () => {
      closed = true;
      mobile.removeEventListener('change',onResize);
      for (const pending of requests.values()) pending.controller.abort();
    };
    showConversation();
    store.load().then(saved => {
      if (closed) return;
      chats = saved;
      activeId = ordered()[0]?.id || '';
    }).catch(() => {storageError = 'Не удалось открыть историю чатов.';}).finally(() => {
      if (closed) return;
      ready = true;
      input.disabled = newChat.disabled = false;
      showList();
      showConversation(true);
    });
  }

  window.ShadowIdle = {mount, unmount};
})();
