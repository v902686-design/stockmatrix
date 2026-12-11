// One stock's full analysis: header, Overview, Fundamental, Technical, Shareholding, Quarterly results, AI summary, My holding.
import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/json.dart';
import '../core/scope.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';

void openStock(BuildContext context, String symbol) {
  if (symbol.isEmpty) return;
  Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => StockScreen(symbol: symbol.toUpperCase())));
}

const _groupOrder = ['Valuation', 'Quality', 'Growth', 'Cash', 'Ownership'];

List<({String name, double points, double max})> fundParts(List<Json> checks) {
  final g = <String, List<int>>{};
  for (final c in checks) {
    final st = asStr(c['status']);
    if (st == 'PASS' || st == 'PART' || st == 'FAIL') {
      final t = g.putIfAbsent(asStr(c['group']) ?? 'Other', () => [0, 0]);
      if (st == 'PASS') t[0]++;
      t[1]++;
    }
  }
  final names = [..._groupOrder.where(g.containsKey), ...g.keys.where((k) => !_groupOrder.contains(k))];
  return [for (final n in names) (name: n, points: g[n]![0].toDouble(), max: g[n]![1].toDouble())];
}

Tone _toneOf(String? s) => switch (s) { 'good' => Tone.good, 'bad' => Tone.bad, 'warn' => Tone.warn, _ => Tone.muted };

bool _isHistoryFlag(String s) => RegExp(r'short history \(').hasMatch(s);

class StockScreen extends StatefulWidget {
  const StockScreen({super.key, required this.symbol});
  final String symbol;
  @override
  State<StockScreen> createState() => _StockScreenState();
}

class _StockScreenState extends State<StockScreen> {
  String exchange = 'NSE', basis = 'consolidated', avg = '';
  bool ai = false, fresh = false;
  late Future<Json> _f;
  Json? _data;
  String tab = 'Overview';
  String? _watchErr;

  Future<Json> _load() async {
    final api = SessionScope.apiOf(context);
    final a = double.tryParse(avg);
    final d = await api.get('/stocks/${Uri.encodeComponent(widget.symbol)}', q: {
      'exchange': exchange, 'basis': basis, 'avg_price': (a != null && a > 0) ? a : null, 'ai': ai, 'refresh': fresh,
    });
    _data = d;
    fresh = false;
    // The server counts this against today's allowance, so refresh the numbers shown on the Account tab.
    Future.microtask(() { if (mounted) SessionScope.of(context).refresh(); });
    return d;
  }

  void _run() => setState(() => _f = _load());

  @override
  void initState() {
    super.initState();
    // _load needs the inherited scope, which is not readable during initState: start after the first frame.
    _f = Future<Json>.delayed(Duration.zero, _load);
  }

  Future<void> _star() async {
    final d = _data;
    if (d == null) return;
    try {
      final r = await SessionScope.apiOf(context).put('/watchlists/star/${asMap(d['result'])['symbol']}');
      setState(() { _data = {...d, 'watched': r['watched']}; _watchErr = null; });
    } on ApiError catch (e) {
      setState(() => _watchErr = e.message);
    }
  }

  Future<void> _options() async {
    final me = SessionScope.of(context).me!;
    final avgC = TextEditingController(text: avg);
    var ex = exchange, ba = basis, aiOn = ai, fr = fresh;
    final go = await showModalBottomSheet<bool>(
      context: context, isScrollControlled: true,
      builder: (c) => StatefulBuilder(builder: (c, set) => Padding(
        padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + MediaQuery.of(c).viewInsets.bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Options', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
          const SizedBox(height: 12),
          const Sub('Exchange'),
          SegmentedButton<String>(segments: const [ButtonSegment(value: 'NSE', label: Text('NSE')), ButtonSegment(value: 'BSE', label: Text('BSE'))], selected: {ex}, onSelectionChanged: (v) => set(() => ex = v.first)),
          const SizedBox(height: 12),
          const Sub('Financials'),
          SegmentedButton<String>(segments: const [ButtonSegment(value: 'consolidated', label: Text('Consolidated')), ButtonSegment(value: 'standalone', label: Text('Standalone'))], selected: {ba}, onSelectionChanged: (v) => set(() => ba = v.first)),
          const SizedBox(height: 12),
          TextField(controller: avgC, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Your average buy price (optional, not stored)')),
          if (me.vis('research.tab.ai')) CheckboxListTile(contentPadding: EdgeInsets.zero, value: aiOn, onChanged: (v) => set(() => aiOn = v ?? false), title: const Text('Add AI summary')),
          CheckboxListTile(contentPadding: EdgeInsets.zero, value: fr, onChanged: (v) => set(() => fr = v ?? false), title: const Text('Refresh data')),
          const SizedBox(height: 8),
          SizedBox(width: double.infinity, child: FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Analyze again'))),
        ]),
      )),
    );
    if (go == true) {
      exchange = ex; basis = ba; ai = aiOn; fresh = fr; avg = avgC.text.replaceAll(RegExp(r'[^0-9.]'), '');
      _run();
    }
  }

  @override
  Widget build(BuildContext context) {
    final watched = _data?['watched'] == true;
    final me = SessionScope.of(context).me!;
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.symbol, style: const TextStyle(fontWeight: FontWeight.w800)),
        actions: [
          if (me.vis('research.watch') && _data != null) IconButton(onPressed: _star, tooltip: watched ? 'Remove from watchlist' : 'Add to watchlist', icon: Icon(watched ? Icons.star : Icons.star_border)),
          IconButton(onPressed: () { fresh = true; _run(); }, tooltip: 'Fetch fresh prices', icon: const Icon(Icons.refresh)),
          IconButton(onPressed: _options, tooltip: 'Options', icon: const Icon(Icons.tune)),
        ],
      ),
      body: FutureBuilder<Json>(
        future: _f,
        builder: (c, s) {
          if (s.connectionState != ConnectionState.done) return const Padding(padding: EdgeInsets.all(16), child: Skeleton(rows: 6));
          if (s.hasError) return Padding(padding: const EdgeInsets.all(16), child: ErrorNote(s.error!, retry: _run));
          return RefreshIndicator(
            onRefresh: () async { fresh = true; _run(); },
            child: ListView(padding: const EdgeInsets.all(16), physics: const AlwaysScrollableScrollPhysics(), children: [
              if (_watchErr != null) Notice(_watchErr!),
              _Result(data: _data ?? s.data!, tab: tab, onTab: (t) => setState(() => tab = t), basis: basis),
            ]),
          );
        },
      ),
    );
  }
}

class _Result extends StatelessWidget {
  const _Result({required this.data, required this.tab, required this.onTab, required this.basis});
  final Json data;
  final String tab, basis;
  final ValueChanged<String> onTab;

  @override
  Widget build(BuildContext context) {
    final me = SessionScope.of(context).me!;
    final advisory = me.advisory;
    final res = asMap(data['result']), view = asMap(data['view']);
    final tech = asMap(res['technical']), fund = asMap(res['fundamental']), con = asMap(res['conclusion']), meta = asMap(res['meta']);
    final ok = fund['available'] == true;
    final fpct = ok ? asNum(fund['pct']) : null, chg = asNum(asMap(view['year'])['day_change_pct']);
    final price = asNum(tech['price']);

    const allTabs = [('fundamental', 'Fundamental'), ('technical', 'Technical'), ('shareholding', 'Shareholding'), ('quarterly', 'Quarterly results'), ('ai', 'AI summary')];
    final tabs = ['Overview', for (final t in allTabs) if (me.vis('research.tab.${t.$1}')) t.$2, if (con['holding'] != null && me.vis('research.call')) 'My holding'];
    final cur = tabs.contains(tab) ? tab : 'Overview';
    final p = Palette.of(context);

    final about = ok ? (asStr(fund['about']) ?? '').trim() : '';
    final missed = [...asStrs(con['watch_fundamental']).take(8), ...asStrs(con['watch_technical']).take(6)];
    final chart = data['chart'] == null ? null : asMap(data['chart']);
    final facts = asMaps(view['facts']), kpis = asMaps(view['kpis']);

    // Premium and Admin see the price chart under every section; Standard accounts see it at the bottom of Overview.
    final priceBlock = <Widget>[
      if (me.vis('research.chart') && chart != null)
        AppCard(title: 'Price, 50-day and 200-day averages', child: _RangedChart(symbol: asStr(res['symbol']) ?? '', exchange: asStr(tech['exchange']) ?? 'NSE', initial: chart, price: price)),
      if (me.vis('research.chart') && chart == null && data['chart_error'] != null) Sub('Price chart unavailable: ${data['chart_error']}'),
    ];

    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      AppCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(asStr(res['name']) ?? asStr(res['symbol']) ?? '', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        Sub('${res['symbol']} · ${tech['exchange']}'),
        const SizedBox(height: 8),
        Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Text(money(price), style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800)),
          const SizedBox(width: 10),
          if (chg != null) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('${chg >= 0 ? '▲' : '▼'} ${signed(chg)}', style: TextStyle(fontWeight: FontWeight.w700, color: p.tone(moveTone(chg))))),
          const Spacer(),
          if (me.vis('research.call')) CallPill(asStr(con['action'])),
        ]),
        if (me.vis('research.call') && asStr(con['detail']) != null) Padding(padding: const EdgeInsets.only(top: 10), child: Text(asStr(con['detail'])!)),
        if (advisory) Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Wrap(spacing: 10, runSpacing: 8, children: [
            _RingButton(pct: fpct, label: 'Fundamental · ${band(fpct).word}', onTap: tabs.contains('Fundamental') ? () => onTab('Fundamental') : null),
            _RingButton(pct: asNum(tech['pct']), label: 'Technical · ${band(asNum(tech['pct'])).word}', onTap: tabs.contains('Technical') ? () => onTab('Technical') : null),
          ]),
        ),
        if (ok && asStr(fund['industry']) != null) Padding(padding: const EdgeInsets.only(top: 10), child: Sub('Sector: ${fund['industry']}${asStr(fund['basis']) != null ? ' · ${_cap(asStr(fund['basis'])!)} financials' : ''}')),
        if (me.vis('research.facts') && facts.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: TileGrid([for (final f in facts) Tile(label: asStr(f['label']) ?? '', value: asStr(f['value']) ?? 'n/a', sub: asStr(f['sub']))])),
      ])),
      Sub('Data as of ${tech['as_of']} · ${meta['cached'] == true ? 'served from cache; pull down or press ↻ for fresh prices' : 'freshly computed'}'),
      const SizedBox(height: 10),
      if (meta['stale_age'] != null && meta['stale_age'] != 0) Notice('Live data could not be refreshed, so this is the last good result from ${((asNum(meta['stale_age']) ?? 0) / 60).floor()} minutes ago.'),
      for (final w in asStrs(con['warnings']).where((w) => !_isHistoryFlag(w))) Notice(w),
      _HistoryNote(asMap(view['history']), present: view['history'] != null),
      if (me.vis('research.facts') && kpis.isNotEmpty) TileGrid([for (final k in kpis) Tile(label: asStr(k['label']) ?? '', value: asStr(k['value']) ?? 'n/a', sub: asStr(k['sub']))]),
      SegTabs(items: tabs, value: cur, onChanged: onTab),
      const SizedBox(height: 12),

      if (cur == 'Overview') ...[
        ok
            ? ScorePanel(title: 'Fundamental · business & value', pct: fpct, parts: fundParts(asMaps(fund['checks'])), words: advisory, note: 'Each bar is how many checks in that group passed.', onOpen: tabs.contains('Fundamental') ? () => onTab('Fundamental') : null)
            : ScorePanel(title: 'Fundamental · business & value', pct: null, parts: const [], words: advisory, note: asStr(fund['reason']) ?? 'Fundamental data is not available for this stock.'),
        ScorePanel(
          title: 'Technical · price trend', pct: asNum(tech['pct']), words: advisory, note: 'Each bar is the points scored in that pillar.',
          parts: [for (final pl in asMaps(tech['pillars'])) if ((asNum(pl['max']) ?? 0) > 0) (name: asStr(pl['name']) ?? '', points: asNum(pl['points']) ?? 0, max: asNum(pl['max']) ?? 0)],
          onOpen: tabs.contains('Technical') ? () => onTab('Technical') : null,
        ),
        if (about.isNotEmpty) AppCard(title: 'The business in brief', child: _More(about)),
        if (missed.isNotEmpty) AppCard(title: 'Checks that missed', sub: 'These did not meet their benchmark. Open Fundamental or Technical for the detail.', child: Wrap(spacing: 6, runSpacing: 6, children: [for (final m in missed) Chip(label: Text(m, style: const TextStyle(fontSize: 12)), visualDensity: VisualDensity.compact)])),
      ],

      if (cur == 'Technical') _Technical(tech, advisory),
      if (cur == 'Fundamental') _Fundamental(fund, ok, advisory),
      if (cur == 'Shareholding') _Shareholding(ok ? asMap(fund['holders']) : {}),
      if (cur == 'Quarterly results') _Quarterly(symbol: asStr(res['symbol']) ?? '', basis: ok ? (asStr(fund['basis']) ?? basis) : basis),
      if (cur == 'AI summary') _AiSummary(asMap(res['ai'])),
      if (cur == 'My holding' && con['holding'] != null) _Holding(asMap(con['holding'])),

      if (advisory) ...priceBlock,
      if (me.vis('research.levels')) _Levels(tech),
      if (me.vis('research.plan') && view['plan'] != null) _Plan(asMap(view['plan'])),
      if (!advisory && cur == 'Overview') ...priceBlock,
      if (advisory) const _ReadGuide(),
      Padding(padding: const EdgeInsets.only(top: 8), child: Sub(SessionScope.of(context).disclaimerText)),
    ]);
  }
}

String _cap(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);

class _RingButton extends StatelessWidget {
  const _RingButton({required this.pct, required this.label, this.onTap});
  final double? pct;
  final String label;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return InkWell(
      onTap: onTap, borderRadius: BorderRadius.circular(24),
      child: Container(
        padding: const EdgeInsets.fromLTRB(6, 6, 14, 6),
        decoration: BoxDecoration(border: Border.all(color: p.border), borderRadius: BorderRadius.circular(24)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Ring(pct: pct, size: 34, stroke: 4), const SizedBox(width: 8),
          Text(label, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
        ]),
      ),
    );
  }
}

class _More extends StatefulWidget {
  const _More(this.text);
  final String text;
  @override
  State<_More> createState() => _MoreState();
}

class _MoreState extends State<_More> {
  bool open = false;
  @override
  Widget build(BuildContext context) {
    final t = widget.text;
    final long = t.length > 260;
    final shown = (!long || open) ? t : '${t.substring(0, 260).replaceAll(RegExp(r'\s\S*$'), '')}…';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(shown),
      if (long) TextButton(onPressed: () => setState(() => open = !open), child: Text(open ? 'Show less' : 'Read more')),
    ]);
  }
}

class _HistoryNote extends StatelessWidget {
  const _HistoryNote(this.h, {required this.present});
  final Json h;
  final bool present;
  @override
  Widget build(BuildContext context) {
    if (!present || h.isEmpty) return const SizedBox.shrink();
    return Notice(asStr(h['body']) ?? '', tone: asStr(h['level']) == 'warn' ? Tone.warn : Tone.muted, title: asStr(h['title']), icon: asStr(h['icon']));
  }
}

class _ReadGuide extends StatelessWidget {
  const _ReadGuide();
  @override
  Widget build(BuildContext context) {
    final t = SessionScope.of(context).me?.readGuide;
    if (t == null || t.length < 6) return const SizedBox.shrink();
    final p = Palette.of(context);
    Widget line(String a, String b, Color c) => Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Text.rich(TextSpan(children: [TextSpan(text: a, style: TextStyle(fontWeight: FontWeight.w800, color: c)), TextSpan(text: ': $b')])));
    return AppCard(title: 'How to read a call', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [line(t[0], t[1], p.good), line(t[2], t[3], p.warn), line(t[4], t[5], p.bad)]));
  }
}

// ---------------------------------------------------------------------------------------------- technical / fundamental
class _Technical extends StatelessWidget {
  const _Technical(this.tech, this.advisory);
  final Json tech;
  final bool advisory;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final pct = asNum(tech['pct']), b = band(pct);
    final checks = asMaps(tech['checks']), pillars = asMaps(tech['pillars']);
    final r = asMap(tech['returns']), risk = asMap(tech['risk']);
    final price = asNum(tech['price']), atr = asNum(risk['atr']);
    Tile ret(String l, String k) { final v = asNum(r[k]); return Tile(label: '$l return', value: v == null ? 'n/a' : signed(v, 1), tone: moveTone(v)); }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      AppCard(child: Row(children: [
        Ring(pct: pct, size: 72, stroke: 8), const SizedBox(width: 14),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Sub('Technical · price trend'),
          if (advisory) ...[Text(b.word, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: p.tone(b.tone))), Text(asStr(tech['advice']) ?? '')]
          else const Text('Score for trend, momentum, relative strength, participation and position.'),
          const SizedBox(height: 4),
          Sub('Compared with: ${asStr(tech['benchmark']) ?? 'n/a'}'),
        ])),
      ])),
      TileGrid([ret('3-month', 'r3'), ret('6-month', 'r6'), ret('12-month', 'r12')]),
      for (final pl in pillars)
        AppCard(
          title: asStr(pl['name']), trailing: Text('${_r(asNum(pl['points']))}/${_r(asNum(pl['max']))}', style: const TextStyle(fontWeight: FontWeight.w800)),
          child: Column(children: [for (final c in checks.where((c) => c['pillar'] == pl['name'])) CheckRow(name: asStr(c['name']) ?? '', status: asStr(c['status']) ?? 'N/A', rule: asStr(c['rule'] ?? c['detail']), value: asStr(c['value']))]),
        ),
      const StatusLegend(),
      TileGrid([
        Tile(label: 'Daily range (ATR)', value: money(atr), sub: atr != null && price != null && price != 0 ? 'about ${(atr / price * 100).toStringAsFixed(1)}% of the price' : null),
        Tile(label: 'Avg daily turnover', value: asNum(risk['value_cr']) == null ? 'n/a' : 'Rs ${fmt(asNum(risk['value_cr']), 1)} Cr'),
      ]),
      for (final f in asStrs(tech['flags']).where((f) => !_isHistoryFlag(f))) Padding(padding: const EdgeInsets.only(bottom: 4), child: Sub('⚠ $f')),
    ]);
  }
}

String _r(double? x) => x == null ? 'n/a' : (((x * 10).round() % 10 == 0) ? '${x.round()}' : x.toStringAsFixed(1));

class _Fundamental extends StatelessWidget {
  const _Fundamental(this.fund, this.ok, this.advisory);
  final Json fund;
  final bool ok, advisory;
  @override
  Widget build(BuildContext context) {
    if (!ok) return Notice(asStr(fund['reason']) ?? 'Fundamental data is not available for this stock.');
    final p = Palette.of(context);
    final checks = asMaps(fund['checks']);
    int count(String s) => checks.where((c) => c['status'] == s).length;
    final rated = count('PASS') + count('PART') + count('FAIL');
    final pct = asNum(fund['pct']), b = band(pct);
    final parts = fundParts(checks);
    final fin = asMap(fund['financials']);
    final compare = asMaps(fund['sector_compare']);
    final info = asMap(fund['info']);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      AppCard(child: Row(children: [
        Ring(pct: pct, size: 72, stroke: 8), const SizedBox(width: 14),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Sub('Fundamental · business & value'),
          if (advisory) ...[Text(b.word, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: p.tone(b.tone))), Text(asStr(fund['advice']) ?? 'Overall score from the checks below.')]
          else const Text('Score for valuation, quality, growth, cash, ownership and balance sheet.'),
          const SizedBox(height: 4),
          Sub('Scored against: ${fund['profile']} · ${fund['basis'] ?? 'n/a'} financials · latest quarter ${asStr(fund['latest_quarter']) ?? 'n/a'}'),
        ])),
      ])),
      TileGrid([
        Tile(label: 'Checks passed', value: '${count('PASS')} of $rated', tone: count('PASS') > 0 ? Tone.good : Tone.muted),
        Tile(label: 'Partly met', value: '${count('PART')} of $rated', tone: count('PART') > 0 ? Tone.warn : Tone.muted),
        Tile(label: 'Not met', value: '${count('FAIL')} of $rated', tone: count('FAIL') > 0 ? Tone.bad : Tone.muted),
      ]),
      for (final g in parts)
        AppCard(
          title: g.name, trailing: Text('${g.points.round()}/${g.max.round()}', style: const TextStyle(fontWeight: FontWeight.w800)),
          child: Column(children: [
            for (final c in checks.where((c) => (asStr(c['group']) ?? 'Other') == g.name && ['PASS', 'PART', 'FAIL'].contains(c['status'])))
              CheckRow(name: asStr(c['name']) ?? '', status: asStr(c['status']) ?? 'N/A', rule: asStr(c['rule'] ?? c['detail']), value: asStr(c['value'])),
          ]),
        ),
      if (checks.any((c) => c['status'] == 'N/A'))
        AppCard(title: 'Not enough data', child: Column(children: [for (final c in checks.where((c) => c['status'] == 'N/A')) CheckRow(name: asStr(c['name']) ?? '', status: 'N/A', rule: asStr(c['rule'] ?? c['detail']), value: asStr(c['value']))])),
      const StatusLegend(),
      if (compare.isNotEmpty)
        AppCard(title: 'Company vs sector', child: Column(children: [
          for (final r in compare) _compareRow(p, r),
        ])),
      if (asList(fin['years']).isNotEmpty) ...[
        ResultsChart(title: 'Annual results', labels: asStrs(fin['years']), revenue: asNums(fin['revenue']), profit: asNums(fin['profit'])),
        ResultsChart(title: 'Quarterly results', labels: asStrs(fin['quarters']), revenue: asNums(fin['q_revenue']), profit: asNums(fin['q_profit'])),
      ],
      if (info.isNotEmpty) AppCard(title: 'Context', child: Column(children: [for (final e in info.entries) KeyValue(e.key, '${e.value}')])),
      for (final n in asStrs(fund['notes'])) Padding(padding: const EdgeInsets.only(bottom: 4), child: Sub('ℹ $n')),
    ]);
  }

  Widget _compareRow(Palette p, Json r) {
    final co = asNum(r['company']), se = asNum(r['sector']);
    final lower = r['lower_is_better'] == true;
    final better = co != null && se != null ? (lower ? co <= se : co >= se) : null;
    final sfx = ['ROE', 'ROCE', 'ROA'].contains(r['metric']) ? '%' : '';
    return KeyValue('${r['metric']}', '${r['company']}$sfx  vs sector ${se == null ? 'n/a' : '${r['sector']}$sfx'}', tone: better == null ? null : (better ? Tone.good : Tone.bad));
  }
}

class _Shareholding extends StatelessWidget {
  const _Shareholding(this.h);
  final Json h;
  @override
  Widget build(BuildContext context) {
    final rows = asMap(h['rows']), periods = asStrs(h['periods']);
    if (rows.isEmpty || periods.isEmpty) return const Sub('Shareholding is not available for this stock.');
    return AppCard(
      title: 'Shareholding (% of company)',
      child: _DataTable(head: periods, rows: [for (final e in rows.entries) (label: e.key, values: [for (final v in asNums(e.value)) v == null ? '–' : v.toStringAsFixed(2)])]),
    );
  }
}

class _Quarterly extends StatelessWidget {
  const _Quarterly({required this.symbol, required this.basis});
  final String symbol, basis;
  @override
  Widget build(BuildContext context) {
    final api = SessionScope.apiOf(context);
    return Loader<Json>(
      key: ValueKey('q$symbol$basis'),
      load: () => api.get('/stocks/$symbol/quarterly', q: {'basis': basis}),
      rows: 4,
      builder: (c, d, reload) {
        final periods = asStrs(d['periods']);
        return AppCard(
          title: 'Quarterly results', sub: '${asStr(d['basis']) ?? basis} · Rs crore unless a row is a percentage · scroll sideways',
          child: _DataTable(head: periods, rows: [
            for (final r in asMaps(d['rows']))
              (label: asStr(r['label']) ?? '', values: [for (final v in asNums(r['values'])) v == null ? '–' : fmt(v, v.abs() < 100 && v != v.roundToDouble() ? 2 : 0)]),
          ]),
        );
      },
    );
  }
}

/// A table with a fixed label column and sideways-scrolling value columns.
class _DataTable extends StatelessWidget {
  const _DataTable({required this.head, required this.rows});
  final List<String> head;
  final List<({String label, List<String> values})> rows;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    const lw = 120.0, cw = 78.0;
    Widget cell(String s, {bool bold = false, Color? color}) => SizedBox(width: cw, height: 34, child: Align(alignment: Alignment.centerRight, child: Text(s, style: TextStyle(fontSize: 13, fontWeight: bold ? FontWeight.w700 : FontWeight.w400, color: color))));
    return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Column(children: [
        const SizedBox(width: lw, height: 34),
        for (final r in rows) Container(width: lw, height: 34, alignment: Alignment.centerLeft, decoration: BoxDecoration(border: Border(top: BorderSide(color: p.row))), child: Text(r.label, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13))),
      ]),
      Expanded(child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Column(children: [
          Row(children: [for (final h in head) cell(h, bold: true, color: p.muted)]),
          for (final r in rows) Container(decoration: BoxDecoration(border: Border(top: BorderSide(color: p.row))), child: Row(children: [for (final v in r.values) cell(v)])),
        ]),
      )),
    ]);
  }
}

class _AiSummary extends StatelessWidget {
  const _AiSummary(this.ai);
  final Json ai;
  @override
  Widget build(BuildContext context) {
    final text = asStr(ai['text']);
    if (text != null && text.isNotEmpty) {
      return AppCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(text), const SizedBox(height: 8),
        Sub('Written by Claude from the numbers above. It explains the result; it does not change it.${ai['cached'] == true ? ' Shared summary, generated earlier today.' : ''}'),
      ]));
    }
    if (asStr(ai['error']) != null) return Notice('AI summary not available: ${ai['error']}');
    return const Sub('Turn on “Add AI summary” in Options (the sliders icon) and analyze again.');
  }
}

class _Holding extends StatelessWidget {
  const _Holding(this.h);
  final Json h;
  @override
  Widget build(BuildContext context) => AppCard(title: 'My holding', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        TileGrid([Tile(label: 'Your average price', value: money(asNum(h['avg_price'])), sub: '${signed(asNum(h['pnl_pct']), 1)} vs now')]),
        Text(asStr(h['advice']) ?? ''),
      ]));
}

class _Levels extends StatelessWidget {
  const _Levels(this.tech);
  final Json tech;
  @override
  Widget build(BuildContext context) {
    final lv = asMap(tech['levels']), price = asNum(tech['price']);
    if (price == null) return const SizedBox.shrink();
    final rows = <(String, double, Tone?)>[];
    for (final (l, k) in [('Trim 2', 'trim2'), ('Trim 1', 'trim1')]) { final v = asNum(lv[k]); if (v != null && v != 0) rows.add((l, v, Tone.warn)); }
    rows.add(('Today', price, null));
    final entries = asMaps(lv['entries']);
    for (var i = 0; i < entries.length; i++) { final v = asNum(entries[i]['price']); if (v != null) rows.add(('Buy zone ${i + 1}', v, Tone.good)); }
    for (final (l, k) in [('Trailing stop', 'trail'), ('Full exit line', 'full_exit')]) { final v = asNum(lv[k]); if (v != null && v != 0) rows.add((l, v, Tone.bad)); }
    return AppCard(
      title: 'Price levels', sub: rows.length == 1 ? 'Not enough price history to compute levels.' : 'Staged zones from the trend rules, as distance from today\'s price.',
      child: Column(children: [
        if (rows.length > 1) for (final r in rows) KeyValue(r.$1, r.$3 == null ? money(r.$2) : '${money(r.$2)}  ${signed((r.$2 / price - 1) * 100, 1)}', tone: r.$3),
      ]),
    );
  }
}

class _Plan extends StatelessWidget {
  const _Plan(this.plan);
  final Json plan;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return AppCard(title: asStr(plan['title']), sub: asStr(plan['basis']), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(asStr(plan['intro']) ?? ''),
      const SizedBox(height: 6),
      for (final s in asList(plan['steps']).map(asList))
        if (s.length >= 2) Padding(
          padding: const EdgeInsets.symmetric(vertical: 5),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Padding(padding: const EdgeInsets.only(top: 6, right: 10), child: Container(width: 10, height: 10, decoration: BoxDecoration(color: p.tone(_toneOf(s.length > 2 ? s[2]?.toString() : null)), shape: BoxShape.circle))),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text('${s[0]}', style: const TextStyle(fontWeight: FontWeight.w700)), Sub('${s[1]}')])),
          ]),
        ),
      const SizedBox(height: 6),
      const Sub('A mechanical plan from the numbers above, not personal advice.'),
    ]));
  }
}

class _RangedChart extends StatefulWidget {
  const _RangedChart({required this.symbol, required this.exchange, required this.initial, required this.price});
  final String symbol, exchange;
  final Json initial;
  final double? price;
  @override
  State<_RangedChart> createState() => _RangedChartState();
}

class _RangedChartState extends State<_RangedChart> {
  static const ranges = ['1M', '3M', '6M', '1Y'];
  String range = '1Y';
  final Map<String, Json> _cache = {};
  bool loading = false;
  String? err;

  Future<void> _pick(String r) async {
    setState(() { range = r; err = null; });
    if (r == '1Y' || _cache.containsKey(r)) return;
    setState(() => loading = true);
    try {
      _cache[r] = await SessionScope.apiOf(context).get('/stocks/${widget.symbol}/chart', q: {'exchange': widget.exchange, 'range': r});
    } on ApiError catch (e) {
      err = e.message;
    }
    if (mounted) setState(() => loading = false);
  }

  @override
  Widget build(BuildContext context) {
    final chart = range == '1Y' ? widget.initial : _cache[range];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SegTabs(items: ranges, value: range, onChanged: _pick),
      const SizedBox(height: 8),
      if (err != null) Notice(err!) else if (loading || chart == null) const Skeleton(rows: 3) else PriceChart(chart: chart),
      const SizedBox(height: 10),
      RangeBar(low: asNum((chart ?? widget.initial)['low52']), high: asNum((chart ?? widget.initial)['high52']), price: widget.price),
    ]);
  }
}
