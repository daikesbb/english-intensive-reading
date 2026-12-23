/* English Intensive Reader
   Classic script, no modules, no fetch, no framework. Designed for file:// use
   and the Firefox 115 ESR / Edge 109 feature baseline. */
(function () {
  'use strict';

  var DATA;
  try {
    DATA = JSON.parse(document.getElementById('article-data').textContent);
  } catch (err) {
    document.getElementById('articleBody').innerHTML = '<p class="no-js">解析数据读取失败：' + esc(String(err && err.message ? err.message : err)) + '</p>';
    return;
  }

  var DICT = {};
  try {
    var dictEl = document.getElementById('dict-data');
    if (dictEl && dictEl.textContent) DICT = JSON.parse(dictEl.textContent);
  } catch (eDict) { DICT = {}; }

  var articles = DATA.articles || [];
  if (!articles.length) {
    document.getElementById('articleBody').innerHTML = '<p class="no-js">没有可显示的文章数据。</p>';
    return;
  }

  var state = {
    articleIndex: 0,
    mode: 'phrase',
    bilingual: false,
    restored: false,
    stack: [],
    active: null,
    comp: null,
    hoverPhrase: null
  };

  var KIND_LABELS = {
    'reading': '阅读',
    'seven-choose-five': '七选五',
    'cloze': '完形填空',
    'bank': '选句填空',
    'grammar': '语法填空'
  };

  function kindOf(a) { return a.kind || 'reading'; }

  function gapset(a) { return a.gaps || a.sevenChooseFive || null; }

  function questionByNumber(a, number) {
    for (var i = 0; i < (a.questions || []).length; i++) {
      if (a.questions[i].number === number) return a.questions[i];
    }
    return null;
  }

  function blankByNumber(gs, number) {
    for (var i = 0; i < ((gs && gs.blanks) || []).length; i++) {
      if (gs.blanks[i].number === number) return gs.blanks[i];
    }
    return null;
  }

  var $ = function (id) { return document.getElementById(id); };
  var body = document.body;
  var articleBody = $('articleBody');
  var panel = $('panel');
  var panelBody = $('panelBody');
  var panelBack = $('panelBack');
  var panelClose = $('panelClose');
  var crumbs = $('crumbs');
  var articleSelect = $('articleSelect');
  var transBtn = $('transBtn');
  var passageBtn = $('passageBtn');
  var variantBtn = $('variantBtn');
  var passageSection = $('passageSection');
  var optsSection = $('optionsSection');
  var questionsSection = $('questionsSection');
  var notice = $('notice');
  var dictSearch = $('dictSearch');

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  var foldSeq = 0;

  function foldBlock(headHtml, bodyHtml) {
    foldSeq += 1;
    var id = 'fold-' + foldSeq;
    return '<div class="fold"><button type="button" class="fold-head" data-fold="' + id + '" aria-expanded="false">' +
      '<span class="fold-text">' + headHtml + '</span><span class="fold-mark" aria-hidden="true">+</span></button>' +
      '<div class="fold-body" id="' + id + '" hidden>' + bodyHtml + '</div></div>';
  }

  function current() { return articles[state.articleIndex]; }

  function closest(node, selector) {
    var el = node;
    while (el && el !== document) {
      if (el.nodeType === 1 && matches(el, selector)) return el;
      el = el.parentNode;
    }
    return null;
  }

  function matches(el, selector) {
    var fn = el.matches || el.msMatchesSelector || el.webkitMatchesSelector;
    return fn ? fn.call(el, selector) : false;
  }

  function indexById(list, id, key) {
    for (var i = 0; i < list.length; i++) {
      if (list[i][key || 'id'] === id) return i;
    }
    return -1;
  }

  function sentenceById(article, id) {
    var i = indexById(article.sentences, id);
    return i < 0 ? null : article.sentences[i];
  }

  function tokenByIndex(article, i) {
    if (article.tokens[i]) return article.tokens[i];
    var off = i - article.tokens.length;
    if (article.optionTokens && article.optionTokens[off]) return article.optionTokens[off];
    var off2 = off - (article.optionTokens ? article.optionTokens.length : 0);
    return (article.blankTokens && article.blankTokens[off2]) || null;
  }

  function occurrenceById(article, id) {
    return article.occurrences[id] || null;
  }

  function phraseKindLabel(kind) {
    var labels = {
      'phrasal-verb': '短语动词',
      'collocation': '固定搭配',
      'pattern': '重要句型',
      'rhetoric': '修辞结构',
      'discourse': '篇章标记',
      'idiom': '习语'
    };
    return labels[kind] || '固定表达';
  }

  function phraseClass(kind) {
    if (kind === 'phrasal-verb' || kind === 'idiom') return 'phrasal';
    if (kind === 'collocation') return 'collocation';
    if (kind === 'pattern') return 'pattern';
    if (kind === 'rhetoric') return 'rhetoric';
    return 'discourse';
  }

  function componentClass(type) {
    var map = {
      subject: 'comp-c1',
      object: 'comp-c2',
      attribute: 'comp-c3',
      adverbial: 'comp-c4',
      other: 'comp-c5',
      clause: 'comp-c5',
      predicate: 'comp-c6'
    };
    return map[type] || 'comp-c5';
  }

  function componentColor(type) {
    var map = {
      subject: 'comp-1',
      object: 'comp-2',
      attribute: 'comp-3',
      adverbial: 'comp-4',
      other: 'comp-5',
      clause: 'comp-5',
      predicate: 'comp-6'
    };
    return map[type] || 'comp-5';
  }

  function safeStore(key, value) {
    try {
      if (value === undefined) return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
    } catch (e) { /* file:// or privacy mode */ }
    return null;
  }

  /* ---------- shell ---------- */

  function renderShell() {
    var a = current();
    document.title = a.title + ' · 英语精读';
    $('docTitle').textContent = a.title;
    $('docMeta').textContent = a.author ? a.author + ' · ' + a.level : a.level;
    $('articleTitle').textContent = a.title;
    $('articleSub').textContent = a.subtitle || '';
    var kl = KIND_LABELS[kindOf(a)] || '英语精读';
    var label = a.articleLabel && a.articleLabel !== kl ? (kl + ' ' + a.articleLabel) : kl;
    $('eyebrow').textContent = label + ' · 精读';
    $('articleMeta').innerHTML = [
      '<span class="strong">' + esc(a.level) + '</span>',
      '<span>' + a.wordCount + ' 词</span>',
      '<span>' + a.sentenceCount + ' 句</span>',
      a.author ? '<span>' + esc(a.author) + '</span>' : '',
      a.date ? '<span>' + esc(a.date) + '</span>' : ''
    ].join('');

    articleSelect.innerHTML = '';
    for (var i = 0; i < articles.length; i++) {
      var opt = document.createElement('option');
      opt.value = String(i);
      opt.textContent = articles[i].title;
      articleSelect.appendChild(opt);
    }
    articleSelect.value = String(state.articleIndex);
    $('articleCtl').style.display = articles.length > 1 ? '' : 'none';

    var gs = gapset(a);
    var hasAnswers = !!(gs && gs.answersAvailable);
    variantBtn.style.display = gs ? '' : 'none';
    variantBtn.disabled = !hasAnswers;
    variantBtn.setAttribute('aria-pressed', state.restored ? 'true' : 'false');
    variantBtn.textContent = state.restored ? '挖空版' : '还原版';
    if (gs && !hasAnswers) variantBtn.title = '原卷答案不可靠或缺失，不提供还原版';

    renderLegend(a);
    renderNotice(a);
    renderFooter(a);
  }

  function renderLegend(a) {
    var kinds = {};
    for (var id in a.phrases) {
      if (a.phrases.hasOwnProperty(id)) kinds[phraseClass(a.phrases[id].kind)] = true;
    }
    var items = [];
    if (kinds.phrasal) items.push('<span><i class="lg-phrasal"></i>短语动词</span>');
    if (kinds.collocation) items.push('<span><i class="lg-collocation"></i>固定搭配</span>');
    if (kinds.pattern) items.push('<span><i class="lg-pattern"></i>句型结构</span>');
    if (kinds.rhetoric) items.push('<span><i class="lg-rhetoric"></i>修辞结构</span>');
    if (kinds.discourse) items.push('<span><i class="lg-discourse"></i>篇章标记</span>');
    $('legend').innerHTML = items.join('') + '<span>点击英文单词、短语或句末编号查看解析</span>';
  }

  function renderNotice(a) {
    var html = '';
    var kind = kindOf(a);
    var gs = gapset(a);
    var label = KIND_LABELS[kind] || '精读';
    if (gs && kind !== 'reading') {
      var shared = kind === 'seven-choose-five' || kind === 'bank';
      if (gs.answersAvailable) {
        html = '<strong>' + esc(label) + '：</strong>当前为' + (state.restored ? '答案还原精读版' : '原始挖空版') +
          (shared ? '。A–G 选项完整保留在文末；' : '。') + '可随时切换。' +
          (gs.answerSource ? '答案依据：' + esc(gs.answerSource) : '');
      } else {
        html = '<strong>' + esc(label) + '：</strong>未获得可靠答案，本页只提供原始挖空版，不猜测、不补全。' +
          (shared ? 'A–G 选项完整保留在文末。' : '');
      }
    } else if (a.intro) {
      html = esc(a.intro);
    }
    notice.innerHTML = html;
    notice.style.display = html ? '' : 'none';
  }

  function renderFooter(a) {
    var s = a.source || {};
    var html = '<p><strong>原文来源：</strong>' + esc(s.name || '未注明') + (s.url ? ' · <a href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer">查看来源</a>' : '') + '</p>';
    html += '<p><strong>版权：</strong>' + esc(s.license || '未注明') + '</p>';
    if (s.note) html += '<p>' + esc(s.note) + '</p>';
    html += '<p>本页为离线单文件精读版，不依赖网络、服务器或外部字体。释义与解析仅供学习参考。</p>';
    $('articleFoot').innerHTML = html;
  }

  /* ---------- article ---------- */

  function renderArticle() {
    var a = current();
    articleBody.innerHTML = '';
    var firstPara = true;
    var byPara = {};
    var i;
    for (i = 0; i < a.segments.length; i++) {
      var seg = a.segments[i];
      if (!byPara[seg.p]) byPara[seg.p] = [];
      byPara[seg.p].push(seg);
    }

    for (var pi = 0; pi < a.paragraphs.length; pi++) {
      var p = a.paragraphs[pi];
      var isHeading = p.kind === 'heading';
      var pEl = document.createElement(isHeading ? 'h3' : 'p');
      pEl.className = isHeading ? 'para heading' : ('para' + (firstPara ? ' lead' : ''));
      pEl.setAttribute('data-para', p.id);
      firstPara = false;

      var sentences = [];
      for (i = 0; i < a.sentences.length; i++) {
        if (a.sentences[i].paragraphId === p.id) sentences.push(a.sentences[i]);
      }

      for (var si = 0; si < sentences.length; si++) {
        var s = sentences[si];
        var sEl = document.createElement('span');
        sEl.className = 'sentence';
        sEl.setAttribute('data-s', s.id);
        sEl.setAttribute('data-para', p.id);

        var btn = document.createElement('button');
        btn.className = 'sent-no';
        btn.type = 'button';
        btn.setAttribute('data-sent', s.id);
        btn.setAttribute('aria-label', '解析第 ' + s.no + ' 句');
        btn.setAttribute('title', '解析第 ' + s.no + ' 句');
        btn.textContent = String(s.no);
        sEl.appendChild(btn);

        var segs = byPara[p.id] || [];
        for (i = 0; i < segs.length; i++) {
          if (segs[i].s === s.id) appendSegment(sEl, segs[i], p.text, a);
        }

        pEl.appendChild(sEl);

        var tr = document.createElement('span');
        tr.className = 'trans';
        tr.textContent = s.translation;
        pEl.appendChild(tr);
        pEl.appendChild(document.createTextNode(' '));
      }
      articleBody.appendChild(pEl);
      appendTablesAfter(a, p.id, articleBody);
      appendFiguresAfter(a, p.id, articleBody);
    }

    renderQuestions(a);
    renderOptions(a);
    renderPassage(a);
    applyMode();
    applyActive();
    applyComp();
  }

  function appendTablesAfter(a, paragraphId, parent) {
    var tables = a.tables || [];
    for (var i = 0; i < tables.length; i++) {
      var t = tables[i];
      if (t.afterParagraph !== paragraphId) continue;
      var wrap = document.createElement('div');
      wrap.className = 'table-wrap';
      var table = document.createElement('table');
      var thead = document.createElement('thead');
      var trh = document.createElement('tr');
      for (var h = 0; h < t.headers.length; h++) {
        var th = document.createElement('th');
        th.textContent = t.headers[h];
        trh.appendChild(th);
      }
      thead.appendChild(trh);
      table.appendChild(thead);
      var tbody = document.createElement('tbody');
      for (var r = 0; r < t.rows.length; r++) {
        var tr = document.createElement('tr');
        for (var c = 0; c < t.rows[r].length; c++) {
          var td = document.createElement('td');
          td.textContent = t.rows[r][c];
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      wrap.appendChild(table);
      parent.appendChild(wrap);
    }
  }

  function appendFiguresAfter(a, paragraphId, parent) {
    var figures = a.figures || [];
    for (var i = 0; i < figures.length; i++) {
      var fig = figures[i];
      if (fig.afterParagraph !== paragraphId || !fig.data) continue;
      var wrap = document.createElement('figure');
      wrap.className = 'figure-wrap';
      var img = document.createElement('img');
      img.src = fig.data;
      img.alt = fig.alt || '';
      img.loading = 'lazy';
      wrap.appendChild(img);
      if (fig.caption) {
        var cap = document.createElement('figcaption');
        cap.textContent = fig.caption;
        wrap.appendChild(cap);
      }
      parent.appendChild(wrap);
    }
  }

  function appendSegment(parent, seg, text, a) {
    var raw = text.slice(seg.a, seg.b);
    if (raw.indexOf('[[') !== -1) {
      appendBlankSegment(parent, raw, seg, a);
      return;
    }
    if (seg.w == null && (!seg.ph || !seg.ph.length) && !seg.hint) {
      parent.appendChild(document.createTextNode(raw));
      return;
    }
    var span = document.createElement('span');
    span.className = 'seg';
    if (seg.hint) span.className += ' grammar-hint';
    span.setAttribute('data-para', seg.p);
    span.setAttribute('data-a', String(seg.a));
    span.setAttribute('data-b', String(seg.b));
    if (seg.w != null) span.setAttribute('data-w', String(seg.w));
    if (seg.ph && seg.ph.length) {
      span.setAttribute('data-p', seg.ph.join(' '));
      if (seg.pc) span.className += ' pc-' + seg.pc;
    }
    span.textContent = raw;
    parent.appendChild(span);
  }

  function appendBlankSegment(parent, raw, seg, a) {
    var re = /\[\[(\d+)\]\]/g;
    var last = 0;
    var m;
    while ((m = re.exec(raw)) !== null) {
      if (m.index > last) parent.appendChild(document.createTextNode(raw.slice(last, m.index)));
      parent.appendChild(makeBlankSpan(Number(m[1]), a, seg, seg.a + m.index, seg.a + m.index + m[0].length));
      last = m.index + m[0].length;
      // Grammar papers print the prompt word in brackets right after the gap.
      var hint = /^\s*[(（]\s*[A-Za-z][A-Za-z'-]*\s*[)）]/.exec(raw.slice(last));
      if (hint) {
        var lead = hint[0].replace(/[(（].*$/, '');
        if (lead) parent.appendChild(document.createTextNode(lead));
        var span = document.createElement('span');
        span.className = 'grammar-hint';
        span.textContent = hint[0].slice(lead.length);
        parent.appendChild(span);
        last += hint[0].length;
      }
    }
    if (last < raw.length) parent.appendChild(document.createTextNode(raw.slice(last)));
  }

  function richInline(text, toks, occs, tag) {
    text = text || '';
    toks = toks || [];
    occs = occs || [];
    var marks = {};
    var i;
    marks[0] = 1;
    marks[text.length] = 1;
    for (i = 0; i < toks.length; i++) { marks[toks[i].start] = 1; marks[toks[i].end] = 1; }
    for (i = 0; i < occs.length; i++) {
      for (var j = 0; j < occs[i].parts.length; j++) {
        marks[occs[i].parts[j].start] = 1;
        marks[occs[i].parts[j].end] = 1;
      }
    }
    var points = Object.keys(marks).map(Number).sort(function (x, y) { return x - y; });
    var out = '';
    for (i = 0; i < points.length - 1; i++) {
      var x = points[i], y = points[i + 1];
      if (x === y) continue;
      var raw = text.slice(x, y);
      var w = null;
      for (var ti = 0; ti < toks.length; ti++) {
        if (toks[ti].start <= x && y <= toks[ti].end) { w = toks[ti].w; break; }
      }
      var pids = [];
      for (var oi = 0; oi < occs.length; oi++) {
        for (var pj = 0; pj < occs[oi].parts.length; pj++) {
          var part = occs[oi].parts[pj];
          if (part.start <= x && y <= part.end) { pids.push(occs[oi].occId); break; }
        }
      }
      if (w == null && !pids.length) { out += esc(raw); continue; }
      var attrs = '';
      if (w != null) attrs += ' data-w="' + w + '"';
      if (pids.length) attrs += ' data-p="' + pids.join(' ') + '"';
      attrs += ' data-para="' + esc(tag || 'inline') + '"';
      out += '<span class="seg option-word"' + attrs + '>' + esc(raw) + '</span>';
    }
    return out;
  }

  function occurrencesWhere(a, filter) {
    var out = [];
    for (var id in a.occurrences) {
      if (!a.occurrences.hasOwnProperty(id)) continue;
      if (filter(a.occurrences[id])) out.push(a.occurrences[id]);
    }
    return out;
  }

  function optionRichHtml(a, opt, number) {
    var occs = [];
    if (a) {
      occs = occurrencesWhere(a, function (o) {
        if (o.scope !== 'option' || o.optionId !== opt.id) return false;
        if (number != null) return o.questionNumber === number;
        return o.questionNumber == null;
      });
    }
    return richInline(opt.text, opt.tokens, occs, 'opt:' + (opt.id || ''));
  }

  function stemRichHtml(a, q) {
    var occs = occurrencesWhere(a, function (o) {
      return o.scope === 'stem' && o.questionNumber === q.number;
    });
    return richInline(q.stem, q.stemTokens, occs, 'stem:' + q.number);
  }

  function stemHtml(a, q) {
    if (q.stemTokens && q.stemTokens.length) return stemRichHtml(a, q);
    return esc(q.stem || '');
  }

  function optionTextHtml(opt) { return richInline(opt.text, opt.tokens, [], 'opt'); }

  /* Resolve an option either from a numbered question or from a shared gapset. */
  function optionByRef(a, number, optionId) {
    var q = number != null ? questionByNumber(a, number) : null;
    var list = (q && q.options && q.options.length) ? q.options : ((gapset(a) || {}).options || []);
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === optionId) return list[i];
    }
    return null;
  }

  function optionContextHtml(a, opt, number) {
    if (!opt) return '';
    var label = (number != null ? '第 ' + esc(number) + ' 题 ' : '') + '选项 ' + esc(opt.id);
    var html = '<div class="ctx-option"><p class="ctx-label">' + label + ' · 整条</p>';
    html += '<p class="ctx-en">' + optionRichHtml(a, opt, number != null ? number : null) + '</p>';
    if (opt.translation) html += '<p class="ctx-zh">' + esc(opt.translation) + '</p>';
    return html + '</div>';
  }

  function stemContextHtml(a, q) {
    if (!q) return '';
    var html = '<div class="ctx-option"><p class="ctx-label">第 ' + esc(q.number) + ' 题 · 题干</p>';
    html += '<p class="ctx-en">' + stemHtml(a, q) + '</p>';
    if (q.stemTranslation) html += '<p class="ctx-zh">' + esc(q.stemTranslation) + '</p>';
    return html + '</div>';
  }

  /* In a word/phrase panel, show the stem or option the word belongs to. */
  function tokenContextHtml(a, t) {
    if (!t || !t.scope) return '';
    if (t.scope === 'option') return optionContextHtml(a, optionByRef(a, t.questionNumber, t.optionId), t.questionNumber);
    if (t.scope === 'stem') return stemContextHtml(a, t.questionNumber != null ? questionByNumber(a, t.questionNumber) : null);
    return '';
  }

  function optionHtml(a, number, optionId) {
    var opt = optionByRef(a, number, optionId);
    if (!opt) return '<div class="empty"><p>找不到该选项。</p></div>';
    var q = number != null ? questionByNumber(a, number) : null;
    var html = '<p class="p-kicker">选项释义 · OPTION ' + esc(opt.id) + '</p>';
    if (q && q.stem) {
      html += '<p class="word-lemma">第 ' + esc(q.number) + ' 题</p>';
      html += '<p class="opt-stem">' + stemHtml(a, q) + '</p>';
      if (q.stemTranslation) html += '<p class="opt-stem-zh">' + esc(q.stemTranslation) + '</p>';
    }
    html += '<h2 class="word-title q-panel-stem">' + optionRichHtml(a, opt, number != null ? number : null) + '</h2>';
    html += '<p class="q-panel-zh">' + esc(opt.translation || '暂无中文翻译') + '</p>';
    html += '<p class="panel-footnote">点击选项中的单词可查看词汇解析，返回键回到本选项。</p>';
    return html;
  }

  function makeBlankSpan(number, a, seg, startOff, endOff) {
    var gs = gapset(a) || {};
    var blank = blankByNumber(gs, number);
    var el;
    if (state.restored && gs.answersAvailable && blank) {
      var text = blank.answerText;
      var letter = blank.answer;
      if (!text && letter) {
        var opt = null;
        for (var j = 0; j < (gs.options || []).length; j++) {
          if (gs.options[j].id === letter) opt = gs.options[j];
        }
        if (opt) {
          el = document.createElement('span');
          el.className = 'restored-answer';
          el.setAttribute('data-qnum', String(number));
          el.innerHTML = '<span class="restored-text">' + optionRichHtml(a, opt, null) + '</span>' +
            '<span class="restored-tag">' + esc(opt.id) + '</span>';
        }
      }
      if (!el && text) {
        el = document.createElement('span');
        el.className = 'restored-answer';
        el.setAttribute('data-qnum', String(number));
        var tag = (kindOf(a) === 'seven-choose-five' || kindOf(a) === 'bank') ? letter : String(number);
        el.innerHTML = '<span class="restored-text">' + blankAnswerHtml(a, blank) + '</span>' +
          '<span class="restored-tag">' + esc(tag) + '</span>';
      }
    }
    if (!el) {
      el = document.createElement('span');
      el.className = 'blank';
      el.setAttribute('data-blank', String(number));
      el.setAttribute('data-qnum', String(number));
      el.setAttribute('role', 'button');
      el.setAttribute('tabindex', '0');
      el.innerHTML = '<span class="blank-line">______</span><span class="blank-no">(' + number + ')</span>';
    }
    // Keep the paragraph offset so component highlighting can reach a blank.
    if (seg) {
      el.className += ' seg';
      el.setAttribute('data-para', seg.p);
      el.setAttribute('data-a', String(startOff != null ? startOff : seg.a));
      el.setAttribute('data-b', String(endOff != null ? endOff : seg.b));
    }
    return el;
  }

  /* Restored answer words stay clickable: the compiler gives every answer
     word a token, so this reuses the same word/phrase click path as body text. */
  function blankAnswerHtml(a, blank) {
    var text = blank.answerText || '';
    var idxs = blank.answerTokenIndices || [];
    var toks = [];
    var base = (a.tokens ? a.tokens.length : 0) + (a.optionTokens ? a.optionTokens.length : 0);
    for (var i = 0; i < idxs.length; i++) {
      var t = a.blankTokens && a.blankTokens[idxs[i]];
      if (!t) continue;
      toks.push({ start: t.start, end: t.end, w: base + idxs[i] });
    }
    if (!toks.length) return esc(text);
    return richInline(text, toks, [], 'blank:' + esc(blank.number));
  }

  /* ---------- questions / options / passage ---------- */

  function collectAnswers(a) {
    var kind = kindOf(a);
    var gs = gapset(a);
    var out = [];
    var i;
    if (kind === 'seven-choose-five' || kind === 'bank') {
      var byId = {};
      for (i = 0; i < ((gs && gs.options) || []).length; i++) byId[gs.options[i].id] = gs.options[i];
      for (i = 0; i < ((gs && gs.blanks) || []).length; i++) {
        var b = gs.blanks[i];
        var opt = b.answer ? byId[b.answer] : null;
        out.push({
          number: b.number,
          text: b.answer ? (b.answer + '（' + (opt ? opt.text : '') + '）') : '未提供答案，待核实'
        });
      }
      return out;
    }
    var qs = a.questions || [];
    for (i = 0; i < qs.length; i++) {
      var q = qs[i];
      var ans = q.answer;
      if (kind === 'grammar') {
        out.push({
          number: q.number,
          text: ans ? (ans + (q.answerZh ? '（' + q.answerZh + '）' : '')) : '未提供答案，待核实'
        });
        continue;
      }
      var text = '';
      for (var oi = 0; oi < (q.options || []).length; oi++) {
        if (q.options[oi].id === ans) text = q.options[oi].text;
      }
      out.push({
        number: q.number,
        text: ans ? (ans + '（' + text + '）') : '未提供答案，待核实'
      });
    }
    return out;
  }

  function answersSource(a) {
    var gs = gapset(a) || {};
    if (gs.answerSource) return gs.answerSource;
    var qs = a.questions || [];
    for (var i = 0; i < qs.length; i++) {
      if (qs[i].answerSource) return qs[i].answerSource;
    }
    return '';
  }

  function answersBlockHtml(a) {
    var lines = collectAnswers(a);
    if (!lines.length) return '';
    var answered = 0;
    for (var ai = 0; ai < lines.length; ai++) {
      if (lines[ai].text.indexOf('未提供答案') !== 0) answered++;
    }
    if (!answered) {
      return '<div class="answers-bar"><p class="answer-pending">原卷未附标准答案，待核实。</p></div>';
    }
    var source = answersSource(a);
    var html = '<div class="answers-bar"><button type="button" class="answers-btn" id="answersBtn" aria-expanded="false" aria-controls="answerList">查看答案</button>';
    html += '<div class="answer-list" id="answerList" hidden>';
    for (var i = 0; i < lines.length; i++) {
      html += '<p class="answer-line"><b>' + esc(lines[i].number) + '.</b> ' + esc(lines[i].text) + '</p>';
    }
    if (source) html += '<p class="answer-source">答案依据：' + esc(source) + '</p>';
    html += '</div></div>';
    return html;
  }

  function renderQuestions(a) {
    var kind = kindOf(a);
    var qs = a.questions || [];
    var answers = answersBlockHtml(a);
    if (!qs.length && !answers) {
      questionsSection.style.display = 'none';
      questionsSection.innerHTML = '';
      return;
    }
    questionsSection.style.display = '';
    var heading = kind === 'cloze' ? '完形填空' : (kind === 'grammar' ? '语法填空' : '试题');
    var html = '<h2>' + heading + (qs.length ? ' <span>' + qs.length + ' 题</span>' : '') + '</h2>';
    for (var i = 0; i < qs.length; i++) {
      var q = qs[i];
      html += '<div class="question" data-q="' + esc(q.number) + '">';
      html += '<p class="q-line"><b class="q-no" data-qnum="' + esc(q.number) + '" role="button" tabindex="0" title="查看本题选项与答案">' + esc(q.number) + '.</b>';
      if (kind === 'grammar') {
        html += ' <span class="q-stem" data-stem-qnum="' + esc(q.number) + '">第 ' + esc(q.number) + ' 空';
        if (q.hint) html += ' <span class="q-hint">(' + esc(q.hint) + ')</span>';
        html += '</span></p>';
      } else {
        html += ' <span class="q-stem" data-stem-qnum="' + esc(q.number) + '" title="点击题干空白处查看本题">' + stemHtml(a, q) + '</span></p>';
        if (q.stemTranslation) html += '<span class="trans q-trans">' + esc(q.stemTranslation) + '</span>';
        var opts = q.options || [];
        if (opts.length) {
          html += '<div class="q-options">';
          for (var j = 0; j < opts.length; j++) {
            var o = opts[j];
            html += '<div class="q-option" data-opt-qnum="' + esc(q.number) + '" data-opt-id="' + esc(o.id) + '" title="点击选项字母查看本选项翻译"><b class="q-letter">' + esc(o.id) + '.</b> <span class="q-option-text">' + optionRichHtml(a, o, q.number) + '</span>';
            if (o.translation) html += '<span class="trans q-trans">' + esc(o.translation) + '</span>';
            html += '</div>';
          }
          html += '</div>';
        }
      }
      html += '</div>';
    }
    html += answers;
    questionsSection.innerHTML = html;
  }

  function renderOptions(a) {
    var gs = gapset(a);
    var kind = kindOf(a);
    var shared = gs && gs.options && gs.options.length && (kind === 'seven-choose-five' || kind === 'bank');
    if (!shared) { optsSection.style.display = 'none'; optsSection.innerHTML = ''; return; }
    optsSection.style.display = '';
    var title = kind === 'bank' ? '选句填空选项' : '七选五选项';
    var first = gs.options[0].id || 'A';
    var lastLetter = gs.options[gs.options.length - 1].id || 'G';
    var html = '<h2>' + title + ' <span>' + esc(first) + '–' + esc(lastLetter) + '</span></h2><ol class="option-list">';
    for (var i = 0; i < gs.options.length; i++) {
      var o = gs.options[i];
      html += '<li class="option" data-opt-row="' + esc(o.id) + '" title="点击选项字母查看本选项翻译"><b class="option-letter">' + esc(o.id) + '</b><div><span class="option-en">' + optionRichHtml(a, o, null) + '</span>';
      if (o.translation) html += '<span class="option-zh">' + esc(o.translation) + '</span>';
      html += '</div></li>';
    }
    html += '</ol>';
    if (gs.answersAvailable) {
      html += '<p class="option-note">切换「还原版」可查看答案句嵌入原文的效果；答案依据：' + esc(gs.answerSource || '数据中标注') + '。</p>';
    } else {
      html += '<p class="option-note">未获得可靠答案，不显示答案或还原版。</p>';
    }
    optsSection.innerHTML = html;
    optsSection.className = 'options-section';
  }

  function paragraphRange(a, pids) {
    var idx = [];
    for (var i = 0; i < pids.length; i++) {
      for (var j = 0; j < a.paragraphs.length; j++) {
        if (a.paragraphs[j].id === pids[i]) idx.push(j);
      }
    }
    if (!idx.length) return '';
    var min = Math.min.apply(null, idx);
    var max = Math.max.apply(null, idx);
    return min === max ? '第 ' + (min + 1) + ' 段' : '第 ' + (min + 1) + '–' + (max + 1) + ' 段';
  }

  function renderPassage(a) {
    var ps = a.passage;
    if (!ps) { passageSection.style.display = 'none'; return; }
    passageSection.style.display = '';
    var html = '<div class="passage-head"><h2>篇章分析</h2><span>大意 · 结构 · 难点</span></div>';
    html += '<div class="passage-block"><h3>文章大意 <em>Main idea</em></h3>';
    html += '<p class="summary-item"><b>中心思想</b>' + esc(ps.summary.mainIdea) + '</p>';
    html += '<p class="summary-item"><b>核心内容</b>' + esc(ps.summary.coreContent) + '</p>';
    html += '<p class="summary-item"><b>作者态度</b>' + esc(ps.summary.attitude) + '</p>';
    html += '<p class="summary-item"><b>重要结论</b>' + esc(ps.summary.conclusion) + '</p></div>';

    html += '<div class="passage-block"><h3>篇章结构 <em>Structure</em></h3>';
    for (var i = 0; i < ps.structure.length; i++) {
      var it = ps.structure[i];
      var anchor = it.paragraphId || (it.paragraphs && it.paragraphs[0]) || '';
      var head = it.title || it.label || '';
      html += '<button type="button" class="structure-item" data-jump="' + esc(anchor) + '">' +
        '<strong>' + esc(head) + '</strong>';
      if (it.paragraphs) html += '<span class="struct-range">' + esc(paragraphRange(a, it.paragraphs)) + '</span>';
      html += '<span>' + esc(it.summary) + '</span>';
      if (it.role || it.logic) {
        html += '<span>' + (it.role ? '<em>作用：</em>' + esc(it.role) : '') +
          (it.logic ? '　<em>逻辑：</em>' + esc(it.logic) : '') + '</span>';
      }
      html += '</button>';
    }
    html += '</div>';

    html += '<div class="passage-block"><h3>阅读难点 <em>Difficulties</em></h3>';
    for (var j = 0; j < ps.difficulties.length; j++) {
      var d = ps.difficulties[j];
      html += '<div class="difficulty"><strong>' + esc(d.title) + '</strong><p>' + esc(d.body) + '</p>' +
        (d.paragraphId ? '<button type="button" data-jump="' + esc(d.paragraphId) + '">定位原文</button>' : '') + '</div>';
    }
    html += '</div>';
    passageSection.innerHTML = html;
  }

  /* ---------- modes / active ---------- */

  function applyMode() {
    var cls = 'mode-' + state.mode + (state.bilingual ? ' bilingual' : '');
    body.className = cls;
    var modeBtns = document.querySelectorAll('[data-mode]');
    for (var i = 0; i < modeBtns.length; i++) {
      var on = modeBtns[i].getAttribute('data-mode') === state.mode;
      modeBtns[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    transBtn.setAttribute('aria-pressed', state.bilingual ? 'true' : 'false');
  }

  function setMode(mode) {
    state.mode = mode;
    safeStore('eir-mode', mode);
    applyMode();
  }

  function toggleBilingual() {
    state.bilingual = !state.bilingual;
    safeStore('eir-bilingual', state.bilingual ? '1' : '0');
    applyMode();
  }

  function toggleRestored() {
    var a = current();
    var gs = gapset(a);
    if (!gs || !gs.answersAvailable) return;
    state.restored = !state.restored;
    safeStore('eir-restored', state.restored ? '1' : '0');
    renderShell();
    renderArticle();
    renderOptions(a);
  }

  function clearActiveClasses() {
    var els = articleBody.querySelectorAll('.is-active-word, .is-active-phrase, .is-active-sentence');
    for (var i = 0; i < els.length; i++) {
      els[i].className = els[i].className.replace(/\bis-active-(word|phrase|sentence)\b/g, '').replace(/\s+/g, ' ').replace(/^\s|\s$/g, '');
    }
  }

  function applyActive() {
    clearActiveClasses();
    var a = current();
    var act = state.active;
    if (!act) return;
    var segs = articleBody.querySelectorAll('.seg');
    var i;
    if (act.type === 'word') {
      for (i = 0; i < segs.length; i++) {
        if (Number(segs[i].getAttribute('data-w')) === act.token) segs[i].className += ' is-active-word';
      }
      if (act.sentence) {
        var sEl = articleBody.querySelector('.sentence[data-s="' + act.sentence + '"]');
        if (sEl) sEl.className += ' is-active-sentence';
      }
    } else if (act.type === 'phrase') {
      for (i = 0; i < segs.length; i++) {
        var ps = (segs[i].getAttribute('data-p') || '').split(/\s+/);
        for (var j = 0; j < ps.length; j++) {
          if (ps[j] === act.occ) { segs[i].className += ' is-active-phrase'; break; }
        }
      }
    } else if (act.type === 'sentence') {
      var sEl2 = articleBody.querySelector('.sentence[data-s="' + act.id + '"]');
      if (sEl2) sEl2.className += ' is-active-sentence';
    }
  }

  function clearComp() {
    var els = articleBody.querySelectorAll('.seg');
    for (var i = 0; i < els.length; i++) {
      els[i].className = els[i].className.replace(/\bcomp-[1-6]\b/g, '').replace(/\s+/g, ' ').replace(/^\s|\s$/g, '');
    }
    state.comp = null;
  }

  function applyComp() { /* components are applied on demand only */ }

  /* ---------- panel ---------- */

  function openView(view, push) {
    if (push !== false) state.stack.push(view);
    state.active = null;
    state.comp = null;
    clearComp();
    var a = current();
    if (view.type === 'word') {
      var t = tokenByIndex(a, view.token);
      state.active = t ? { type: 'word', token: view.token, sentence: t.sentenceId } : null;
    } else if (view.type === 'phrase') {
      state.active = { type: 'phrase', occ: view.occ };
    } else if (view.type === 'sentence') {
      state.active = { type: 'sentence', id: view.id };
    }
    applyActive();
    renderPanel();
    if (window.innerWidth <= 980) panel.className = panel.className.replace(/\bopen\b/g, '').replace(/\s+$/, '') + ' open';
  }

  function replaceView(view) {
    state.stack[state.stack.length - 1] = view;
    openView(view, false);
  }

  function back() {
    if (state.stack.length <= 1) return;
    state.stack.pop();
    var view = state.stack[state.stack.length - 1];
    openView(view, false);
  }

  function closePanel() {
    state.stack = [];
    state.active = null;
    state.comp = null;
    clearComp();
    clearActiveClasses();
    renderPanel();
    panel.className = panel.className.replace(/\bopen\b/g, '').replace(/\s+$/, '');
  }

  function renderPanel() {
    var a = current();
    if (!state.stack.length) {
      panelBack.disabled = true;
      crumbs.innerHTML = '<span>精读助手</span>';
      panelBody.innerHTML = emptyPanelHtml();
      return;
    }
    panelBack.disabled = state.stack.length <= 1;
    crumbs.innerHTML = crumbsHtml();
    var view = state.stack[state.stack.length - 1];
    if (view.type === 'word') panelBody.innerHTML = wordHtml(a, view.token);
    else if (view.type === 'phrase') panelBody.innerHTML = phraseHtml(a, view.occ);
    else if (view.type === 'sentence') panelBody.innerHTML = sentenceHtml(a, view.id);
    else if (view.type === 'question') panelBody.innerHTML = questionHtml(a, view.number);
    else if (view.type === 'option') panelBody.innerHTML = optionHtml(a, view.number, view.optionId);
    else if (view.type === 'search') panelBody.innerHTML = searchHtml(view.query);
    else if (view.type === 'dict') panelBody.innerHTML = dictWordHtml(a, view.word);
  }

  function crumbLabel(a, view) {
    if (view.type === 'word') {
      var t = tokenByIndex(a, view.token);
      return t ? t.text : '单词';
    }
    if (view.type === 'phrase') {
      var o = occurrenceById(a, view.occ);
      return o ? o.display : '短语';
    }
    if (view.type === 'question') return '第 ' + view.number + ' 题';
    if (view.type === 'option') return '选项 ' + view.optionId;
    if (view.type === 'search') return '查词';
    if (view.type === 'dict') return view.word || '词条';
    var s = sentenceById(a, view.id);
    return s ? '第 ' + s.no + ' 句' : '句子';
  }

  function crumbsHtml() {
    var a = current();
    var out = [];
    for (var i = 0; i < state.stack.length; i++) {
      if (i) out.push('<span>›</span>');
      if (i === state.stack.length - 1) out.push('<b>' + esc(crumbLabel(a, state.stack[i])) + '</b>');
      else out.push('<button type="button" data-crumb="' + i + '">' + esc(crumbLabel(a, state.stack[i])) + '</button>');
    }
    return out.join('');
  }

  function emptyPanelHtml() {
    return '<div class="empty"><div class="empty-mark">读</div>' +
      '<p><strong>点击正文开始精读</strong></p>' +
      '<p>单词：查看本文义、词性、音标与例句</p>' +
      '<p>短语：查看含义、结构、搭配与拓展</p>' +
      '<p>句末编号：查看逐句翻译与句法拆解</p>' +
      '<p class="small">短语模式下，点击短语会优先打开短语解析；<br>短语面板内再点单词即可进入词汇解析，返回键回到短语。</p>' +
      '<p class="small">提示：按住 Alt 点击单词可跳过短语，直接查词。</p></div>';
  }

  function senseIndex(v, id) {
    if (!v || !v.pos) return null;
    for (var i = 0; i < v.pos.length; i++) {
      for (var j = 0; j < v.pos[i].senses.length; j++) {
        if (v.pos[i].senses[j].id === id) return { pos: v.pos[i].pos, sense: v.pos[i].senses[j], posIndex: i, senseIndex: j };
      }
    }
    return null;
  }

  function wordHtml(a, tokenIndex) {
    var t = tokenByIndex(a, tokenIndex);
    if (!t) return '<div class="empty"><p>找不到该词。</p></div>';
    var v = a.vocab[t.vocab];
    if (!v) return '<div class="empty"><p>缺少词汇数据：' + esc(t.text) + '</p></div>';
    var lemmaKey = (v.lemma || t.vocab || '').toLowerCase();
    var d = DICT[lemmaKey] || DICT[(t.vocab || '').toLowerCase()] || null;
    var ctx = senseIndex(v, t.sense);
    var html = '<p class="p-kicker">词汇解析 · WORD</p>';
    html += '<h2 class="word-title">' + esc(t.text) + '</h2>';
    if (v.ipa) {
      html += '<p class="word-ipa">' + esc(v.ipa) + '</p>';
    } else if (d && (d.ukphone || d.usphone)) {
      var dIpas = [];
      if (d.ukphone) dIpas.push('英 /' + d.ukphone + '/');
      if (d.usphone && d.usphone !== d.ukphone) dIpas.push('美 /' + d.usphone + '/');
      html += '<p class="word-ipa">' + esc(dIpas.join('  ')) + '</p>';
    }
    if (t.text.toLowerCase() !== v.lemma) {
      html += '<p class="word-lemma">原形 <b>' + esc(v.lemma) + '</b>' + (t.formLabel ? ' · 此处为' + esc(t.formLabel) : '') + '</p>';
    } else if (v.lemma && v.lemma.toLowerCase() !== t.text.toLowerCase()) {
      html += '<p class="word-lemma">原形 <b>' + esc(v.lemma) + '</b></p>';
    }

    html += '<div class="tag-row"><span class="tag accent">本文义</span>';
    if (t.optionId) html += '<span class="tag">' + (t.questionNumber != null ? '第 ' + esc(t.questionNumber) + ' 题选项 ' : '选项 ') + esc(t.optionId) + '</span>';
    if (ctx && ctx.sense.special) html += '<span class="tag warm">' + esc(ctx.sense.special) + '</span>';
    if (ctx) html += '<span class="tag">' + esc(ctx.pos) + '</span>';
    html += '</div>';

    html += tokenContextHtml(a, t);

    if (ctx) {
      html += '<div class="sense">';
      html += '<div class="sense-head"><span class="pos">' + esc(ctx.pos) + '</span><span class="ctx">本文语境义</span></div>';
      if (ctx.sense.special) {
        html += '<div class="sense-special"><b>' + esc(ctx.sense.special) + '：</b>' + esc(ctx.sense.contrast || '注意该义项与常见含义的区别。') + '</div>';
      }
      var ctxBody = (ctx.sense.en ? exampleHtml(ctx.sense.en, ctx.sense.enZh) : '') +
        (ctx.sense.note ? '<p class="sense-note">' + esc(ctx.sense.note) + '</p>' : '');
      if (ctxBody) {
        html += foldBlock('<span class="sense-def-inline">' + esc(ctx.sense.zh) + '</span><span class="mini">例句</span>', ctxBody);
      } else {
        html += '<p class="sense-plain"><span class="sense-def-inline">' + esc(ctx.sense.zh) + '</span></p>';
      }
      html += '</div>';
    } else {
      html += '<p class="sense-note">该词条缺少本文义项，以下列出主要义项。</p>';
    }

    var otherRows = '';
    if (d && d.pos) {
      for (var dp in d.pos) {
        if (!d.pos.hasOwnProperty(dp) || !d.pos[dp] || !d.pos[dp].length) continue;
        otherRows += '<div class="sense-plain"><span class="pos-inline">' + esc(dp) + '</span><span class="sense-def-inline">' + esc(d.pos[dp].join('；')) + '</span></div>';
      }
    } else if (v.pos) {
      for (var pi = 0; pi < v.pos.length; pi++) {
        for (var si = 0; si < v.pos[pi].senses.length; si++) {
          var sn = v.pos[pi].senses[si];
          if (ctx && ctx.sense.id === sn.id) continue;
          var body = (sn.en ? exampleHtml(sn.en, sn.enZh) : '') +
            (sn.note ? '<p class="sense-note">' + esc(sn.note) + '</p>' : '');
          var otherHead = '<span class="pos-inline">' + esc(v.pos[pi].pos) + '</span><span class="sense-def-inline">' + esc(sn.zh) + '</span>';
          if (body) otherRows += foldBlock(otherHead, body);
          else otherRows += '<div class="sense-plain">' + otherHead + '</div>';
        }
      }
    }
    if (otherRows) {
      html += '<h3 class="subhead">常用义项</h3>' + otherRows;
    }
    if (d && d.examples && d.examples.length) {
      html += '<h3 class="subhead">词典例句</h3>';
      for (var dei = 0; dei < d.examples.length; dei++) {
        html += exampleHtml(d.examples[dei].en, d.examples[dei].zh);
      }
    }

    if (v.collocations && v.collocations.length) {
      html += '<h3 class="subhead">固定搭配</h3>';
      for (var ci = 0; ci < v.collocations.length; ci++) {
        var c = v.collocations[ci];
        var cbody = (c.en ? exampleHtml(c.en, c.enZh || '') : '') +
          (c.note ? '<p class="sense-note">' + esc(c.note) + '</p>' : '');
        var collocHead = '<b>' + esc(c.text) + '</b><span class="fold-zh">' + esc(c.zh) + '</span>';
        if (cbody) html += foldBlock(collocHead, cbody);
        else html += '<div class="sense-plain">' + collocHead + '</div>';
      }
    }
    if (v.synonyms && v.synonyms.length) {
      html += '<h3 class="subhead">近义表达</h3><div class="kv">';
      for (var yi = 0; yi < v.synonyms.length; yi++) {
        var y = v.synonyms[yi];
        html += '<div class="kv-row"><b>' + esc(y.text) + '</b><span>' + esc(y.diff || y.zh || '') + '</span></div>';
      }
      html += '</div>';
    }
    if (v.confusables && v.confusables.length) {
      html += '<h3 class="subhead">易混辨析</h3><div class="kv">';
      for (var di = 0; di < v.confusables.length; di++) {
        var d = v.confusables[di];
        html += '<div class="kv-row"><b>' + esc(d.text) + '</b><span>' + esc(d.diff) + (d.en ? '<br>' + esc(d.en) + ' ' + esc(d.enZh || '') : '') + '</span></div>';
      }
      html += '</div>';
    }
    if (v.note) html += '<p class="panel-footnote">' + esc(v.note) + '</p>';

    var phr = phrasesForToken(a, tokenIndex);
    if (phr.length) {
      html += '<h3 class="subhead">此处所属短语</h3><div class="chips">';
      for (var hi = 0; hi < phr.length; hi++) {
        html += '<button type="button" class="chip warm" data-occ="' + esc(phr[hi].occId) + '">' + esc(phr[hi].display) + ' <span class="mini">' + esc(phraseKindLabel(phr[hi].kind)) + '</span></button>';
      }
      html += '</div>';
    }

    if (t.sentenceId) {
      html += '<button type="button" class="textbtn" data-sent="' + esc(t.sentenceId) + '">查看所在句解析</button>';
    }
    return html;
  }

  function exampleHtml(en, zh) {
    return '<div class="example"><span class="en">' + esc(en) + '</span><span class="zh">' + esc(zh || '') + '</span></div>';
  }

  function phrasesForToken(a, tokenIndex) {
    var out = [];
    for (var id in a.occurrences) {
      if (!a.occurrences.hasOwnProperty(id)) continue;
      var occ = a.occurrences[id];
      if (occ.tokenIndices && occ.tokenIndices.indexOf(tokenIndex) !== -1) {
        out.push(occ);
      }
    }
    out.sort(function (x, y) { return x.start - y.start; });
    return out;
  }

  function phraseHtml(a, occId) {
    var occ = occurrenceById(a, occId);
    if (!occ) return '<div class="empty"><p>找不到该短语。</p></div>';
    var p = a.phrases[occ.phraseId];
    var s = sentenceById(a, occ.sentenceId);
    var html = '<p class="p-kicker">短语解析 · PHRASE</p>';
    html += '<h2 class="phrase-title">' + esc(p.display) + '</h2>';
    html += '<span class="phrase-kind">' + esc(phraseKindLabel(p.kind)) + '</span>';
    html += '<div class="meaning-box"><strong>本文义：</strong>' + esc(p.contextMeaning || p.meaning) + '</div>';
    if (occ.scope === 'option') {
      html += optionContextHtml(a, optionByRef(a, occ.questionNumber, occ.optionId), occ.questionNumber);
    } else if (occ.scope === 'stem') {
      html += stemContextHtml(a, occ.questionNumber != null ? questionByNumber(a, occ.questionNumber) : null);
    }
    html += '<div class="kv">';
    if (p.meaning && p.contextMeaning && p.meaning !== p.contextMeaning) html += '<div class="kv-row"><b>基本义</b><span>' + esc(p.meaning) + '</span></div>';
    if (p.structure) html += '<div class="kv-row"><b>语法结构</b><span>' + esc(p.structure) + '</span></div>';
    if (p.usage) html += '<div class="kv-row"><b>使用场景</b><span>' + esc(p.usage) + '</span></div>';
    html += '</div>';

    html += '<h3 class="subhead">短语内单词 <span class="mini">点击查词，返回键回到短语</span></h3>';
    html += '<div class="phrase-tokens">';
    var seen = {};
    for (var i = 0; i < (occ.tokenIndices || []).length; i++) {
      var ti = occ.tokenIndices[i];
      var t = tokenByIndex(a, ti);
      if (!t) continue;
      var key = ti;
      if (seen[key]) continue;
      seen[key] = true;
      var v = a.vocab[t.vocab];
      var sens = senseIndex(v, t.sense);
      html += '<button type="button" class="tok" data-word="' + ti + '" title="' + esc(sens ? sens.sense.zh : '') + '">' + esc(t.text) + (sens ? '<span class="mini">' + esc(shortSense(sens.sense.zh)) + '</span>' : '') + '</button>';
    }
    html += '</div>';

    if (p.examples && p.examples.length) {
      html += '<h3 class="subhead">双语例句</h3>';
      for (var ei = 0; ei < p.examples.length; ei++) {
        var ex = p.examples[ei];
        html += '<div class="example"><span class="en">' + esc(ex.en) + '</span><span class="zh">' + esc(ex.zh) + '</span></div>';
      }
    }

    if (p.extensions && p.extensions.length) {
      html += '<h3 class="subhead">同类搭配</h3>';
      for (var xi = 0; xi < p.extensions.length; xi++) {
        var x = p.extensions[xi];
        var xbody = (x.diff ? '<p class="sense-note">' + esc(x.diff) + '</p>' : '') +
          (x.en ? exampleHtml(x.en, x.enZh || '') : '');
        var extHead = '<b>' + esc(x.text) + '</b><span class="fold-zh">' + esc(x.zh || '') + '</span>';
        if (xbody) html += foldBlock(extHead, xbody);
        else html += '<div class="sense-plain">' + extHead + '</div>';
      }
    }

    if (p.notes) html += '<p class="panel-footnote">' + esc(p.notes) + '</p>';

    var others = overlappingOccurrences(a, occId);
    if (others.length) {
      html += '<h3 class="subhead">同处其他短语</h3><div class="chips">';
      for (var oi = 0; oi < others.length; oi++) {
        html += '<button type="button" class="chip" data-occ="' + esc(others[oi].occId) + '">' + esc(others[oi].display) + '</button>';
      }
      html += '</div>';
    }

    if (s) {
      html += '<button type="button" class="textbtn" data-sent="' + esc(s.id) + '">查看所在句解析</button>';
    }
    var occCount = (p.occurrences || []).length;
    if (occCount > 1) {
      html += '<h3 class="subhead">本文出现位置</h3><div class="chips">';
      for (var ii = 0; ii < p.occurrences.length; ii++) {
        var o = p.occurrences[ii];
        var occSent = o.sentenceId ? sentenceById(a, o.sentenceId) : null;
        html += '<button type="button" class="chip' + (o.occId === occId ? ' warm' : '') + '" data-occ-scroll="' + esc(o.occId) + '">第 ' + (ii + 1) + ' 处' + (occSent ? ' · 第 ' + esc(occSent.no) + ' 句' : ' · 选项') + '</button>';
      }
      html += '</div>';
    }
    return html;
  }

  function shortSense(zh) {
    var s = String(zh || '');
    if (s.length <= 12) return s;
    return s.slice(0, 11) + '…';
  }

  function overlappingOccurrences(a, occId) {
    var base = occurrenceById(a, occId);
    if (!base) return [];
    var out = [];
    for (var id in a.occurrences) {
      if (!a.occurrences.hasOwnProperty(id) || id === occId) continue;
      var o = a.occurrences[id];
      if (o.sentenceId !== base.sentenceId) continue;
      var hit = false;
      for (var i = 0; i < base.parts.length && !hit; i++) {
        for (var j = 0; j < o.parts.length; j++) {
          if (base.parts[i].start < o.parts[j].end && base.parts[i].end > o.parts[j].start) { hit = true; break; }
        }
      }
      if (hit) out.push(o);
    }
    out.sort(function (x, y) { return x.start - y.start; });
    return out;
  }

  function questionHtml(a, number) {
    var kind = kindOf(a);
    var q = questionByNumber(a, number);
    var gs = gapset(a);
    var blank = blankByNumber(gs, number);
    var answer = q ? q.answer : (blank ? blank.answer : null);
    var source = (q && q.answerSource) || (blank && blank.answerSource) || (gs && gs.answerSource) || '';
    var html = '<p class="p-kicker">' + esc(KIND_LABELS[kind] || '试题') + ' · 第 ' + esc(number) + ' 题</p>';
    var stemText = (q && q.stem && q.stem.indexOf('第 ' + number + ' 空') !== 0) ? q.stem : ('第 ' + number + ' 空');
    html += '<h2 class="word-title q-panel-stem">' + (q && q.stemTokens && q.stemTokens.length ? stemRichHtml(a, q) : esc(stemText)) + '</h2>';
    if (q && q.stemTranslation) html += '<p class="q-panel-zh">' + esc(q.stemTranslation) + '</p>';
    if (q && q.hint) html += '<p class="q-hint-line">提示词：<b>(' + esc(q.hint) + ')</b></p>';

    var opts = (q && q.options && q.options.length) ? q.options : ((gs && gs.options) || []);
    var optNumber = (q && q.options && q.options.length) ? number : null;
    if (opts.length) {
      html += '<div class="q-panel-options">';
      for (var i = 0; i < opts.length; i++) {
        var o = opts[i];
        var key = answer && (answer === o.id);
        html += '<div class="q-panel-option' + (key ? ' is-key' : '') + '">' +
          '<div class="q-panel-head"><b class="q-letter">' + esc(o.id) + '</b><span class="q-en">' + optionRichHtml(a, o, optNumber) + '</span></div>';
        if (o.translation) html += '<p class="q-zh">' + esc(o.translation) + '</p>';
        html += '</div>';
      }
      html += '</div>';
    }

    var shown = answer;
    if (answer) {
      if (q && kind === 'grammar') {
        shown = answer + (q.answerZh ? '（' + q.answerZh + '）' : '');
      } else if (blank && blank.answerText) {
        shown = answer + '（' + blank.answerText + '）';
      } else if (q) {
        for (var oi = 0; oi < (q.options || []).length; oi++) {
          if (q.options[oi].id === answer) shown = answer + '（' + q.options[oi].text + '）';
        }
      }
      html += '<div class="q-panel-answer"><b>答案：' + esc(shown) + '</b>';
      if (source) html += '<span class="q-source">' + esc(source) + '</span>';
      html += '</div>';
    } else {
      html += '<div class="q-panel-answer pending">答案：' + esc((q && q.answerNote) || '原卷未附标准答案，待核实') + '</div>';
    }
    if (kind === 'grammar' && q && q.hint) {
      html += '<p class="panel-footnote">语法填空：先看空所在句中缺少什么成分，再由括号里的提示词决定词形或时态。</p>';
    }
    return html;
  }

  function sentenceHtml(a, id) {
    var s = sentenceById(a, id);
    if (!s) return '<div class="empty"><p>找不到该句。</p></div>';
    var html = '<p class="p-kicker">逐句解析 · SENTENCE ' + s.no + '</p>';
    html += '<h2 class="word-title" style="font-size:1.28rem">第 ' + s.no + ' 句</h2>';
    html += '<div class="sent-quote">' + esc(s.text) + '</div>';
    html += '<p class="sent-trans"><b>翻译：</b>' + esc(s.translation) + '</p>';
    if (s.literal && s.literal !== s.translation) html += '<p class="sent-trans"><b>直译：</b>' + esc(s.literal) + '</p>';
    if (s.skeleton) html += '<div class="skeleton"><b>句子主干：</b>' + esc(s.skeleton) + '</div>';

    if (s.components && s.components.length) {
      html += '<h3 class="subhead">句子成分 <span class="mini">点击成分，在原文中高亮</span></h3><div class="comp-list">';
      for (var ci = 0; ci < s.components.length; ci++) {
        var c = s.components[ci];
        html += '<button type="button" class="comp-btn ' + componentClass(c.type) + '" data-comp="' + ci + '">' +
          '<span class="role">' + esc(c.role) + '</span><span class="frag">' + esc(c.frag) + '</span>' +
          (c.note ? '<span class="note">' + esc(c.note) + '</span>' : '') + '</button>';
      }
      html += '</div>';
    }

    if (s.grammar && s.grammar.length) {
      html += '<h3 class="subhead">语法结构</h3>';
      for (var gi = 0; gi < s.grammar.length; gi++) {
        var g = s.grammar[gi];
        html += '<div class="grammar"><strong>' + esc(g.title) + '</strong><p>' + esc(g.explain) + '</p></div>';
      }
    }
    if (s.tips && s.tips.length) {
      html += '<h3 class="subhead">理解提示 / 易错点</h3><ul class="tip-list">';
      for (var ti = 0; ti < s.tips.length; ti++) {
        var tip = s.tips[ti];
        if (tip && typeof tip === 'object') tip = tip.text || tip.tip || '';
        html += '<li>' + esc(tip) + '</li>';
      }
      html += '</ul>';
    }

    var ph = phrasesForSentence(a, s.id);
    if (ph.length) {
      html += '<h3 class="subhead">本句短语</h3><div class="chips">';
      for (var pi = 0; pi < ph.length; pi++) {
        html += '<button type="button" class="chip warm" data-occ="' + esc(ph[pi].occId) + '">' + esc(ph[pi].display) + '</button>';
      }
      html += '</div>';
    }
    html += '<button type="button" class="textbtn" data-locate="' + esc(s.id) + '">在原文中定位本句</button>';
    return html;
  }

  function phrasesForSentence(a, sid) {
    var out = [];
    for (var id in a.occurrences) {
      if (!a.occurrences.hasOwnProperty(id)) continue;
      if (a.occurrences[id].sentenceId === sid) out.push(a.occurrences[id]);
    }
    out.sort(function (x, y) { return x.start - y.start; });
    return out;
  }


  /* ---------- dictionary search (exact + prefix + substring + typo + zh) ---------- */

  var searchIndex = null;

  function flattenVocabZh(v) {
    var parts = [];
    var pos = v.pos || [];
    for (var i = 0; i < pos.length; i++) {
      var senses = pos[i].senses || [];
      for (var j = 0; j < senses.length; j++) {
        if (senses[j].zh) parts.push(senses[j].zh);
      }
    }
    return parts.join('；');
  }

  function flattenDictZh(d) {
    var parts = [];
    var pos = d.pos || {};
    for (var k in pos) {
      if (pos.hasOwnProperty(k) && pos[k] && pos[k].length) {
        parts.push(pos[k].join('；'));
      }
    }
    return parts.join('；');
  }

  function buildSearchIndex() {
    if (searchIndex) return searchIndex;
    var map = {};
    var k;
    for (k in DICT) {
      if (!DICT.hasOwnProperty(k)) continue;
      var d = DICT[k];
      var low = k.toLowerCase();
      map[low] = {
        word: d.word || k,
        lower: low,
        ipa: d.ukphone ? ('/' + d.ukphone + '/') : (d.usphone ? ('/' + d.usphone + '/') : ''),
        zh: flattenDictZh(d)
      };
    }
    for (var ai = 0; ai < articles.length; ai++) {
      var voc = articles[ai].vocab || {};
      for (k in voc) {
        if (!voc.hasOwnProperty(k)) continue;
        var v = voc[k];
        var l = (v.lemma || k).toLowerCase();
        if (!map[l]) {
          map[l] = {
            word: v.lemma || k,
            lower: l,
            ipa: v.ipa || '',
            zh: flattenVocabZh(v)
          };
        } else if (!map[l].zh) {
          map[l].zh = flattenVocabZh(v);
        }
      }
    }
    var list = [];
    for (k in map) {
      if (map.hasOwnProperty(k)) list.push(map[k]);
    }
    searchIndex = list;
    return list;
  }

  function editDistance(a, b, maxDist) {
    var la = a.length, lb = b.length;
    if (Math.abs(la - lb) > maxDist) return maxDist + 1;
    var prev = [], curr = [], i, j;
    for (j = 0; j <= lb; j++) prev[j] = j;
    for (i = 1; i <= la; i++) {
      curr[0] = i;
      var rowMin = curr[0];
      var ca = a.charAt(i - 1);
      for (j = 1; j <= lb; j++) {
        var cost = ca === b.charAt(j - 1) ? 0 : 1;
        var v = prev[j] + 1;
        if (curr[j - 1] + 1 < v) v = curr[j - 1] + 1;
        if (prev[j - 1] + cost < v) v = prev[j - 1] + cost;
        curr[j] = v;
        if (v < rowMin) rowMin = v;
      }
      if (rowMin > maxDist) return maxDist + 1;
      for (j = 0; j <= lb; j++) prev[j] = curr[j];
    }
    return prev[lb];
  }

  function findTokenForWord(a, lowerWord) {
    var toks = a.tokens || [];
    for (var i = 0; i < toks.length; i++) {
      var v = a.vocab && a.vocab[toks[i].vocab];
      if (toks[i].vocab === lowerWord || (v && v.lemma && v.lemma.toLowerCase() === lowerWord)) return i;
    }
    return -1;
  }

  function searchDict(rawQuery) {
    var q = String(rawQuery || '').replace(/^\s+|\s+$/g, '').toLowerCase();
    if (!q) return [];
    var idx = buildSearchIndex();
    var a = current();
    var vocab = a.vocab || {};
    var isZh = /[^\x00-\x7f]/.test(q);
    var maxDist = q.length >= 5 ? 2 : (q.length >= 3 ? 1 : 0);
    var hits = [];

    for (var i = 0; i < idx.length; i++) {
      var item = idx[i];
      var score = 0;
      if (isZh) {
        var zPos = item.zh.indexOf(q);
        if (zPos === -1) continue;
        score = 600 - Math.min(zPos, 200) - Math.min(item.zh.length, 100) * 0.2;
      } else {
        var w = item.lower;
        if (w === q) score = 1000;
        else if (w.indexOf(q) === 0) score = 800 - w.length;
        else if (w.indexOf(q) > 0) score = 500 - w.indexOf(q) - w.length;
        else if (maxDist > 0) {
          var d = editDistance(q, w, maxDist);
          if (d <= maxDist) score = 300 - d * 80 - Math.abs(w.length - q.length);
        }
        if (!score) continue;
      }
      var inArticle = !!vocab[item.lower];
      if (inArticle) score += 60;
      hits.push({ item: item, score: score, inArticle: inArticle });
    }

    hits.sort(function (x, y) { return y.score - x.score; });
    return hits.slice(0, 25);
  }

  function searchHtml(query) {
    var q = String(query || '').replace(/^\s+|\s+$/g, '');
    if (!q) return '<div class="empty"><p>输入英文单词（支持前缀和拼写容错）或中文关键字即可检索。</p></div>';
    var hits = searchDict(q);
    var html = '<p class="p-kicker">查词搜索 · SEARCH</p>';
    html += '<h2 class="word-title" style="font-size:1.3rem">' + esc(q) + '</h2>';
    if (!hits.length) {
      return html + '<div class="empty"><p>未找到匹配“' + esc(q) + '”的词条。</p><p class="small">可尝试缩短词干、检查拼写或换一个中文词。</p></div>';
    }
    html += '<p class="search-meta">找到 ' + hits.length + ' 条匹配结果（支持前缀、容错拼写与中文反查）</p><div class="search-list">';
    for (var i = 0; i < hits.length; i++) {
      var h = hits[i];
      var it = h.item;
      var preview = it.zh.length > 48 ? (it.zh.slice(0, 47) + '…') : it.zh;
      html += '<button type="button" class="search-item" data-search-word="' + esc(it.lower) + '">' +
        '<div class="search-head"><span><span class="search-word">' + esc(it.word) + '</span>' +
        (it.ipa ? '<span class="search-ipa">' + esc(it.ipa) + '</span>' : '') + '</span>' +
        '<span class="search-badge' + (h.inArticle ? '' : ' dict') + '">' + (h.inArticle ? '本文' : '词库') + '</span></div>' +
        (preview ? '<p class="search-zh">' + esc(preview) + '</p>' : '') +
        '</button>';
    }
    html += '</div>';
    return html;
  }

  function dictWordHtml(a, lowerWord) {
    var d = DICT[lowerWord];
    var v = a.vocab && a.vocab[lowerWord];
    var tokIdx = findTokenForWord(a, lowerWord);
    if (!d && !v) return '<div class="empty"><p>找不到词条：' + esc(lowerWord) + '</p></div>';
    var title = (d && d.word) || (v && v.lemma) || lowerWord;
    var html = '<p class="p-kicker">离线词典 · DICTIONARY</p>';
    html += '<h2 class="word-title">' + esc(title) + '</h2>';
    if (d && (d.ukphone || d.usphone)) {
      var ipas = [];
      if (d.ukphone) ipas.push('英 /' + d.ukphone + '/');
      if (d.usphone && d.usphone !== d.ukphone) ipas.push('美 /' + d.usphone + '/');
      html += '<p class="word-ipa">' + esc(ipas.join('  ')) + '</p>';
    } else if (v && v.ipa) {
      html += '<p class="word-ipa">' + esc(v.ipa) + '</p>';
    }

    if (v && tokIdx >= 0) {
      html += '<p><button type="button" class="textbtn" data-word="' + tokIdx + '">查看本文语境解析</button></p>';
    }

    if (d && d.pos) {
      html += '<h3 class="subhead">词典释义</h3>';
      for (var p in d.pos) {
        if (!d.pos.hasOwnProperty(p) || !d.pos[p] || !d.pos[p].length) continue;
        html += '<div class="sense-plain"><span class="pos-inline">' + esc(p) + '</span><span class="sense-def-inline">' + esc(d.pos[p].join('；')) + '</span></div>';
      }
    } else if (v && v.pos) {
      html += '<h3 class="subhead">本文词条</h3>';
      for (var pi = 0; pi < v.pos.length; pi++) {
        var gs = [];
        for (var si = 0; si < (v.pos[pi].senses || []).length; si++) gs.push(v.pos[pi].senses[si].zh);
        html += '<div class="sense-plain"><span class="pos-inline">' + esc(v.pos[pi].pos) + '</span><span class="sense-def-inline">' + esc(gs.join('；')) + '</span></div>';
      }
    }

    if (d && d.examples && d.examples.length) {
      html += '<h3 class="subhead">双语例句</h3>';
      for (var ei = 0; ei < d.examples.length; ei++) {
        html += exampleHtml(d.examples[ei].en, d.examples[ei].zh);
      }
    }
    return html;
  }

  /* ---------- interactions ---------- */

  function pickPhrase(ids) {
    var best = null;
    for (var i = 0; i < ids.length; i++) {
      var o = occurrenceById(current(), ids[i]);
      if (!o) continue;
      if (!best) { best = o; continue; }
      var len = o.end - o.start;
      var bestLen = best.end - best.start;
      if (len < bestLen) best = o;
      else if (len === bestLen && o.priority < best.priority) best = o;
    }
    return best;
  }

  function findSegmentForToken(tokenIndex) {
    var els = articleBody.querySelectorAll('.seg[data-w]');
    for (var i = 0; i < els.length; i++) {
      if (Number(els[i].getAttribute('data-w')) === tokenIndex) return els[i];
    }
    return null;
  }

  function findSegmentForOcc(occId) {
    var els = articleBody.querySelectorAll('.seg[data-p]');
    for (var i = 0; i < els.length; i++) {
      var ps = (els[i].getAttribute('data-p') || '').split(/\s+/);
      for (var j = 0; j < ps.length; j++) if (ps[j] === occId) return els[i];
    }
    return null;
  }

  function scrollToEl(el) {
    if (!el) return;
    var rect = el.getBoundingClientRect();
    var top = rect.top + (window.pageYOffset || document.documentElement.scrollTop || 0) - 110;
    if (top < 0) top = 0;
    window.scrollTo(0, top);
  }

  function flashEl(el) {
    if (!el) return;
    el.className = el.className.replace(/\bflash\b/g, '');
    setTimeout(function () { el.className += ' flash'; }, 10);
    setTimeout(function () { el.className = el.className.replace(/\bflash\b/g, '').replace(/\s+/g, ' ').replace(/^\s|\s$/g, ''); }, 1700);
  }

  function locateSentence(id) {
    var a = current();
    var s = sentenceById(a, id);
    if (!s) return;
    var el = articleBody.querySelector('.sentence[data-s="' + id + '"]');
    if (el) { scrollToEl(el); flashEl(el); }
  }

  function locateParagraph(id) {
    var el = articleBody.querySelector('[data-para="' + id + '"]');
    if (el) { scrollToEl(el); flashEl(el); }
  }

  function highlightComponent(index) {
    var view = state.stack[state.stack.length - 1];
    if (!view || view.type !== 'sentence') return;
    var a = current();
    var s = sentenceById(a, view.id);
    if (!s || !s.components[index]) return;
    clearComp();
    var c = s.components[index];
    var color = componentColor(c.type);
    var segs = articleBody.querySelectorAll('.seg');
    for (var i = 0; i < segs.length; i++) {
      if (segs[i].getAttribute('data-para') !== s.paragraphId) continue;
      var sa = Number(segs[i].getAttribute('data-a'));
      var sb = Number(segs[i].getAttribute('data-b'));
      for (var j = 0; j < c.parts.length; j++) {
        var pa = s.start + c.parts[j].start;
        var pb = s.start + c.parts[j].end;
        if (sa >= pa && sb <= pb) {
          segs[i].className += ' ' + color;
          break;
        }
      }
    }
    state.comp = index;
  }

  function clearCompHighlight() {
    clearComp();
    var btns = panelBody.querySelectorAll('[data-comp]');
    for (var i = 0; i < btns.length; i++) btns[i].setAttribute('aria-pressed', 'false');
  }

  articleBody.addEventListener('click', function (ev) {
    var t = ev.target;
    var qEl = closest(t, '[data-qnum]');
    if (qEl && !closest(t, '.seg[data-w]')) {
      openView({ type: 'question', number: Number(qEl.getAttribute('data-qnum')) });
      return;
    }
    var sentBtn = closest(t, '[data-sent]');
    if (sentBtn) {
      var sid = sentBtn.getAttribute('data-sent');
      var active = state.stack.length && state.stack[state.stack.length - 1];
      if (active && active.type === 'sentence' && active.id === sid) return;
      openView({ type: 'sentence', id: sid });
      return;
    }
    var seg = closest(t, '.seg');
    var a = current();
    if (seg) {
      var tokenIndex = seg.getAttribute('data-w');
      var pids = (seg.getAttribute('data-p') || '').split(/\s+/);
      var hasPhrase = pids.length && pids[0];
      if (hasPhrase && state.mode === 'phrase' && !ev.altKey) {
        var occ = pickPhrase(pids);
        if (occ) { openView({ type: 'phrase', occ: occ.occId }); return; }
      }
      if (tokenIndex != null && tokenIndex !== '') {
        openView({ type: 'word', token: Number(tokenIndex) });
        return;
      }
      if (hasPhrase && state.mode !== 'pure' && !ev.altKey) {
        var occ2 = pickPhrase(pids);
        if (occ2) { openView({ type: 'phrase', occ: occ2.occId }); return; }
      }
      if (state.mode === 'syntax') {
        var sEl = closest(seg, '.sentence');
        if (sEl) openView({ type: 'sentence', id: sEl.getAttribute('data-s') });
      }
      return;
    }
    if (state.mode === 'syntax') {
      var sEl2 = closest(t, '.sentence');
      if (sEl2) openView({ type: 'sentence', id: sEl2.getAttribute('data-s') });
    }
  });

  articleBody.addEventListener('mouseover', function (ev) {
    var seg = closest(ev.target, '.seg[data-p]');
    if (!seg) return;
    if (state.mode === 'pure') return;
    var pids = (seg.getAttribute('data-p') || '').split(/\s+/);
    if (!pids.length || !pids[0]) return;
    if (state.hoverPhrase === pids[0]) return;
    state.hoverPhrase = pids[0];
    var segs = articleBody.querySelectorAll('.seg[data-p]');
    for (var i = 0; i < segs.length; i++) {
      var ps = (segs[i].getAttribute('data-p') || '').split(/\s+/);
      for (var j = 0; j < ps.length; j++) {
        if (ps[j] === pids[0]) { segs[i].className += ' is-hover-phrase'; break; }
      }
    }
  });

  articleBody.addEventListener('mouseout', function (ev) {
    var seg = closest(ev.target, '.seg[data-p]');
    if (!seg) return;
    var to = ev.relatedTarget;
    if (to && closest(to, '.seg[data-p]') && closest(to, '.seg[data-p]').getAttribute('data-p') === seg.getAttribute('data-p')) return;
    var els = articleBody.querySelectorAll('.is-hover-phrase');
    for (var i = 0; i < els.length; i++) els[i].className = els[i].className.replace(/\bis-hover-phrase\b/g, '').replace(/\s+/g, ' ').replace(/^\s|\s$/g, '');
    state.hoverPhrase = null;
  });

  /* panel clicks */
  panelBody.addEventListener('click', function (ev) {
    var t = ev.target;
    var foldBtn = closest(t, '[data-fold]');
    if (foldBtn) {
      var foldEl = document.getElementById(foldBtn.getAttribute('data-fold'));
      if (foldEl) {
        foldEl.hidden = !foldEl.hidden;
        foldBtn.setAttribute('aria-expanded', foldEl.hidden ? 'false' : 'true');
        var mark = foldBtn.querySelector('.fold-mark');
        if (mark) mark.textContent = foldEl.hidden ? '+' : '−';
      }
      return;
    }
    var optSeg = closest(t, '.seg');
    if (optSeg) {
      var optPids = (optSeg.getAttribute('data-p') || '').split(/\s+/).filter(Boolean);
      if (optPids.length) {
        var optOcc = pickPhrase(optPids);
        if (optOcc) { openView({ type: 'phrase', occ: optOcc.occId }); return; }
      }
      var optW = optSeg.getAttribute('data-w');
      if (optW != null && optW !== '') { openView({ type: 'word', token: Number(optW) }); return; }
    }
    var qBtn = closest(t, '[data-qnum]');
    if (qBtn) {
      openView({ type: 'question', number: Number(qBtn.getAttribute('data-qnum')) });
      return;
    }
    var comp = closest(t, '[data-comp]');
    if (comp) {
      var idx = Number(comp.getAttribute('data-comp'));
      var btns = panelBody.querySelectorAll('[data-comp]');
      for (var i = 0; i < btns.length; i++) btns[i].setAttribute('aria-pressed', 'false');
      if (state.comp === idx) { clearCompHighlight(); return; }
      comp.setAttribute('aria-pressed', 'true');
      highlightComponent(idx);
      return;
    }
    var sword = closest(t, '[data-search-word]');
    if (sword) {
      var lw = sword.getAttribute('data-search-word');
      var cur = current();
      var ti = findTokenForWord(cur, lw);
      if (ti >= 0) openView({ type: 'word', token: ti });
      else openView({ type: 'dict', word: lw });
      return;
    }
    var word = closest(t, '[data-word]');
    if (word) {
      openView({ type: 'word', token: Number(word.getAttribute('data-word')) });
      return;
    }
    var occ = closest(t, '[data-occ]');
    if (occ) {
      openView({ type: 'phrase', occ: occ.getAttribute('data-occ') });
      return;
    }
    var occScroll = closest(t, '[data-occ-scroll]');
    if (occScroll) {
      var el = findSegmentForOcc(occScroll.getAttribute('data-occ-scroll'));
      scrollToEl(el);
      return;
    }
    var sent = closest(t, '[data-sent]');
    if (sent) {
      openView({ type: 'sentence', id: sent.getAttribute('data-sent') });
      return;
    }
    var loc = closest(t, '[data-locate]');
    if (loc) {
      locateSentence(loc.getAttribute('data-locate'));
      return;
    }
    var jump = closest(t, '[data-jump]');
    if (jump) {
      locateParagraph(jump.getAttribute('data-jump'));
      return;
    }
  });

  panel.addEventListener('click', function (ev) {
    var crumb = closest(ev.target, '[data-crumb]');
    if (crumb) {
      var i = Number(crumb.getAttribute('data-crumb'));
      state.stack = state.stack.slice(0, i + 1);
      var view = state.stack[state.stack.length - 1];
      openView(view, false);
    }
  });

  panelBack.addEventListener('click', back);
  panelClose.addEventListener('click', closePanel);
  transBtn.addEventListener('click', toggleBilingual);
  passageBtn.addEventListener('click', function () {
    if (!passageSection) return;
    scrollToEl(passageSection);
    flashEl(passageSection.querySelector('.passage-block') || passageSection);
  });
  variantBtn.addEventListener('click', toggleRestored);

  articleSelect.addEventListener('change', function () {
    state.articleIndex = Number(articleSelect.value);
    state.stack = [];
    state.active = null;
    state.comp = null;
    state.restored = false;
    panel.className = panel.className.replace(/\bopen\b/g, '').replace(/\s+$/, '');
    renderShell();
    renderArticle();
    window.scrollTo(0, 0);
  });

  passageSection.addEventListener('click', function (ev) {
    var jump = closest(ev.target, '[data-jump]');
    if (jump) locateParagraph(jump.getAttribute('data-jump'));
  });

  questionsSection.addEventListener('click', function (ev) {
    var seg = closest(ev.target, '.seg');
    if (seg) {
      var pids = (seg.getAttribute('data-p') || '').split(/\s+/).filter(Boolean);
      if (pids.length) {
        var occ = pickPhrase(pids);
        if (occ) { openView({ type: 'phrase', occ: occ.occId }); return; }
      }
      var w = seg.getAttribute('data-w');
      if (w != null && w !== '') { openView({ type: 'word', token: Number(w) }); return; }
    }
    var qBtn = closest(ev.target, '[data-qnum]');
    if (qBtn) { openView({ type: 'question', number: Number(qBtn.getAttribute('data-qnum')) }); return; }
    var optBox = closest(ev.target, '[data-opt-qnum]');
    if (optBox) {
      openView({
        type: 'option',
        number: Number(optBox.getAttribute('data-opt-qnum')),
        optionId: optBox.getAttribute('data-opt-id')
      });
      return;
    }
    var stemBox = closest(ev.target, '[data-stem-qnum]');
    if (stemBox) { openView({ type: 'question', number: Number(stemBox.getAttribute('data-stem-qnum')) }); return; }
    if (ev.target && ev.target.id === 'answersBtn') {
      var list = document.getElementById('answerList');
      if (!list) return;
      list.hidden = !list.hidden;
      ev.target.setAttribute('aria-expanded', list.hidden ? 'false' : 'true');
      ev.target.textContent = list.hidden ? '查看答案' : '收起答案';
    }
  });

  optsSection.addEventListener('click', function (ev) {
    var seg = closest(ev.target, '.seg');
    if (seg) {
      var pids = (seg.getAttribute('data-p') || '').split(/\s+/).filter(Boolean);
      if (pids.length) {
        var occ = pickPhrase(pids);
        if (occ) { openView({ type: 'phrase', occ: occ.occId }); return; }
      }
      var w = seg.getAttribute('data-w');
      if (w != null && w !== '') { openView({ type: 'word', token: Number(w) }); return; }
      return;
    }
    var opt = closest(ev.target, '[data-opt-row]');
    if (opt) {
      var id = opt.getAttribute('data-opt-row');
      var all = optsSection.querySelectorAll('.option');
      for (var i = 0; i < all.length; i++) all[i].className = all[i].className.replace(/\bis-selected\b/g, '').replace(/\s+/g, ' ').replace(/^\s|\s$/g, '');
      opt.className += ' is-selected';
      openView({ type: 'option', number: null, optionId: id });
    }
  });

  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape') {
      if (panel.className.indexOf('open') !== -1) closePanel();
    }
    if (ev.altKey && ev.key === 'ArrowLeft') {
      if (state.stack.length > 1) back();
    }
  });


  var searchTimer = null;
  function triggerSearch(q) {
    var trimmed = String(q || '').replace(/^\s+|\s+$/g, '');
    if (!trimmed) return;
    var top = state.stack.length ? state.stack[state.stack.length - 1] : null;
    if (top && top.type === 'search') replaceView({ type: 'search', query: trimmed });
    else openView({ type: 'search', query: trimmed });
  }
  if (dictSearch) {
    dictSearch.addEventListener('input', function () {
      if (searchTimer) clearTimeout(searchTimer);
      var val = dictSearch.value;
      searchTimer = setTimeout(function () { triggerSearch(val); }, 140);
    });
    dictSearch.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') {
        if (searchTimer) clearTimeout(searchTimer);
        triggerSearch(dictSearch.value);
      }
    });
  }

  /* ---------- boot ---------- */

  var modeBtns = document.querySelectorAll('[data-mode]');
  for (var mi = 0; mi < modeBtns.length; mi++) {
    modeBtns[mi].addEventListener('click', function () {
      setMode(this.getAttribute('data-mode'));
    });
  }

  var storedMode = safeStore('eir-mode');
  if (storedMode === 'pure' || storedMode === 'phrase' || storedMode === 'syntax') state.mode = storedMode;
  state.bilingual = safeStore('eir-bilingual') === '1';
  state.restored = safeStore('eir-restored') === '1';

  renderShell();
  renderArticle();
  renderPanel();
})();
