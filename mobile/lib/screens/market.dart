import 'package:flutter/material.dart';
import '../core/format.dart';
import '../core/json.dart';
import '../core/scope.dart';
import '../widgets/charts.dart';
import '../widgets/common.dart';
import 'stock.dart';

class MarketScreen extends StatelessWidget {
  const MarketScreen({super.key});
  @override
  Widget build(BuildContext context) {
    final api = SessionScope.apiOf(context);
    return SafeArea(
      child: Loader<Json>(
        load: () => api.get('/market'),
        builder: (c, d, reload) => RefreshIndicator(
          onRefresh: reload,
          child: ListView(padding: const EdgeInsets.all(16), physics: const AlwaysScrollableScrollPhysics(), children: _body(c, d)),
        ),
      ),
    );
  }

  List<Widget> _body(BuildContext c, Json d) {
    final m = d['market'] == null ? null : asMap(d['market']);
    final head = Padding(padding: const EdgeInsets.only(bottom: 12), child: Text('Market', style: Theme.of(c).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)));
    if (m == null) return [head, Notice(asStr(d['message']) ?? 'Market data is not available right now.', tone: Tone.warn, title: 'Market data unavailable')];
    final p = Palette.of(c);
    final idx = asMaps(m['indices']);
    final b = m['breadth'] == null ? null : asMap(m['breadth']);
    final sectors = asMaps(m['sectors']).map((s) => (name: asStr(s['name']) ?? '', pct: asNum(s['pct']) ?? 0)).toList();
    return [
      head,
      Row(children: [
        Container(width: 9, height: 9, decoration: BoxDecoration(color: m['open'] == true ? p.good : p.muted, shape: BoxShape.circle)),
        const SizedBox(width: 6),
        Sub('${m['open'] == true ? 'Market open' : 'Market closed'} · as of ${asStr(m['as_of']) ?? ''}'),
      ]),
      const SizedBox(height: 12),
      if (idx.isNotEmpty)
        TileGrid([
          for (final i in idx)
            Tile(
              label: asStr(i['name']) ?? '', value: fmt(asNum(i['price']), 2),
              sub: '${(asNum(i['pct']) ?? 0) >= 0 ? '▲' : '▼'} ${signed(asNum(i['pct']))}', tone: moveTone(asNum(i['pct'])),
            ),
        ]),
      if (b != null) _Health(b),
      _Movers('Top gainers', asMaps(m['gainers'])),
      _Movers('Top losers', asMaps(m['losers'])),
      if (sectors.isNotEmpty) AppCard(title: 'Sector performance today', sub: asStr(m['as_of']), child: MoveBars(sectors)),
    ];
  }
}

class _Health extends StatelessWidget {
  const _Health(this.b);
  final Json b;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final adv = asNum(b['advances']) ?? 0, dec = asNum(b['declines']) ?? 0, unc = asNum(b['unchanged']) ?? 0;
    final tot = adv + dec + unc == 0 ? 1.0 : adv + dec + unc;
    int f(double v) => (v / tot * 1000).round().clamp(1, 1000);
    return AppCard(
      title: 'Market health', sub: 'Advances against declines · ${asStr(b['sentiment']) ?? ''}',
      child: Column(children: [
        ClipRRect(borderRadius: BorderRadius.circular(6), child: SizedBox(height: 12, child: Row(children: [
          Expanded(flex: f(adv), child: Container(color: p.good)),
          Expanded(flex: f(unc), child: Container(color: p.muted)),
          Expanded(flex: f(dec), child: Container(color: p.bad)),
        ]))),
        const SizedBox(height: 8),
        Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text('▲ ${adv.round()}', style: TextStyle(color: p.good, fontWeight: FontWeight.w600)),
          Text('${unc.round()} unchanged', style: TextStyle(color: p.muted)),
          Text('▼ ${dec.round()}', style: TextStyle(color: p.bad, fontWeight: FontWeight.w600)),
        ]),
      ]),
    );
  }
}

class _Movers extends StatelessWidget {
  const _Movers(this.title, this.rows);
  final String title;
  final List<Json> rows;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return AppCard(
      title: title,
      child: rows.isEmpty
          ? const Sub('Nothing to show.')
          : Column(children: [
              for (final r in rows)
                InkWell(
                  onTap: () => openStock(context, asStr(r['symbol']) ?? ''),
                  child: Container(
                    padding: const EdgeInsets.symmetric(vertical: 9),
                    decoration: BoxDecoration(border: Border(top: BorderSide(color: p.row))),
                    child: Row(children: [
                      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text(asStr(r['symbol']) ?? '', style: TextStyle(fontWeight: FontWeight.w700, color: p.accent)),
                        Text(asStr(r['name']) ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: p.muted)),
                      ])),
                      Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                        Text(money(asNum(r['price']))),
                        Text('${(asNum(r['pct']) ?? 0) >= 0 ? '▲' : '▼'} ${signed(asNum(r['pct']))}', style: TextStyle(fontSize: 12, color: p.tone(moveTone(asNum(r['pct']))))),
                      ]),
                    ]),
                  ),
                ),
            ]),
    );
  }
}
