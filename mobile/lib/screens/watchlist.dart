import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/json.dart';
import '../core/scope.dart';
import '../widgets/common.dart';
import '../widgets/stock_search.dart';
import 'stock.dart';

class WatchlistScreen extends StatefulWidget {
  const WatchlistScreen({super.key});
  @override
  State<WatchlistScreen> createState() => _WatchlistScreenState();
}

class _WatchlistScreenState extends State<WatchlistScreen> {
  int? _active;
  int _tick = 0;
  String? _msg;

  Future<void> _act(Future<dynamic> Function() fn, {VoidCallback? after}) async {
    setState(() => _msg = null);
    try {
      await fn();
      after?.call();
      if (mounted) setState(() => _tick++);
    } on ApiError catch (e) {
      if (mounted) setState(() => _msg = e.message);
    }
  }

  Future<void> _create() async {
    final api = SessionScope.apiOf(context);
    final name = await _ask(context, 'New watchlist', 'e.g. Defence stocks');
    if (name == null || name.isEmpty) return;
    await _act(() async { final r = await api.post('/watchlists', {'name': name}); _active = asNum(r['id'])?.toInt(); });
  }

  Future<void> _rename(Json cur) async {
    final api = SessionScope.apiOf(context);
    final name = await _ask(context, 'Rename watchlist', asStr(cur['name']) ?? '', initial: asStr(cur['name']));
    if (name == null || name.isEmpty) return;
    await _act(() => api.patch('/watchlists/${cur['id']}', {'name': name}));
  }

  Future<void> _delete(Json cur) async {
    final api = SessionScope.apiOf(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('Delete “${cur['name']}”?'),
        content: Text('This removes the list and its ${cur['count']} stocks. It cannot be undone.'),
        actions: [TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')), TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Delete'))],
      ),
    );
    if (ok != true) return;
    await _act(() => api.del('/watchlists/${cur['id']}'), after: () => _active = null);
  }

  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    final api = s.api;
    final me = s.me!;
    return SafeArea(
      child: Loader<Json>(
        key: ValueKey('lists$_tick'),
        load: () => api.get('/watchlists'),
        builder: (c, d, reload) {
          final lists = asMaps(d['lists']);
          final cur = lists.isEmpty ? null : lists.firstWhere((l) => asNum(l['id'])?.toInt() == _active, orElse: () => lists.first);
          return RefreshIndicator(
            onRefresh: reload,
            child: ListView(padding: const EdgeInsets.all(16), physics: const AlwaysScrollableScrollPhysics(), children: [
              Row(children: [
                Expanded(child: Text('Watchlists', style: Theme.of(c).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800))),
                if (me.vis('watch.manage')) PopupMenuButton<String>(
                  onSelected: (v) { if (v == 'new') { _create(); } else if (cur != null && v == 'rename') { _rename(cur); } else if (cur != null && v == 'delete') { _delete(cur); } },
                  itemBuilder: (_) => [
                    const PopupMenuItem(value: 'new', child: Text('New watchlist')),
                    if (cur != null) const PopupMenuItem(value: 'rename', child: Text('Rename this list')),
                    if (cur != null) const PopupMenuItem(value: 'delete', child: Text('Delete this list')),
                  ],
                ),
              ]),
              if (lists.length > 1) ...[
                SegTabs(
                  items: [for (final l in lists) '${l['name']} (${l['count']})'],
                  value: cur == null ? '' : '${cur['name']} (${cur['count']})',
                  onChanged: (v) => setState(() => _active = asNum(lists[[for (final l in lists) '${l['name']} (${l['count']})'].indexOf(v)]['id'])?.toInt()),
                ),
                const SizedBox(height: 12),
              ],
              if (_msg != null) Notice(_msg!),
              if (cur != null && me.vis('watch.add')) ...[
                StockSearch(hint: 'Search a stock to add', onPick: (sym) => _act(() => api.post('/watchlists/${cur['id']}/stocks', {'symbol': sym}))),
                const SizedBox(height: 12),
              ],
              if (cur == null) const Sub('No watchlist yet. Use the menu to create one.') else _Stocks(listId: asNum(cur['id'])!.toInt(), tick: _tick, onChanged: () => setState(() => _tick++), onError: (m) => setState(() => _msg = m)),
              const SizedBox(height: 8),
              Sub('Each list holds up to ${me.watchlistMax} stocks, and you can keep up to ${asNum(d['lists_max'])?.toInt() ?? 5} lists. Prices and scores refresh after the market closes (about 15:45 IST).'),
            ]),
          );
        },
      ),
    );
  }
}

class _Stocks extends StatelessWidget {
  const _Stocks({required this.listId, required this.tick, required this.onChanged, required this.onError});
  final int listId, tick;
  final VoidCallback onChanged;
  final ValueChanged<String> onError;
  @override
  Widget build(BuildContext context) {
    final s = SessionScope.of(context);
    return Loader<Json>(
      key: ValueKey('stocks$listId-$tick'),
      load: () => s.api.get('/watchlists/$listId/stocks'),
      builder: (c, d, reload) {
        return _StockList(listId: listId, initial: asMaps(d['stocks']), onChanged: onChanged, onError: onError);
      },
    );
  }
}

/// Holds its own copy of the rows so a swiped-away stock leaves the tree in the same frame (Dismissible requires that).
class _StockList extends StatefulWidget {
  const _StockList({required this.listId, required this.initial, required this.onChanged, required this.onError});
  final int listId;
  final List<Json> initial;
  final VoidCallback onChanged;
  final ValueChanged<String> onError;
  @override
  State<_StockList> createState() => _StockListState();
}

class _StockListState extends State<_StockList> {
  late List<Json> rows = [...widget.initial];

  Future<void> _remove(Json r) async {
    setState(() => rows.removeWhere((x) => x['symbol'] == r['symbol']));
    try {
      await SessionScope.apiOf(context).del('/watchlists/${widget.listId}/stocks/${r['symbol']}');
    } on ApiError catch (e) {
      widget.onError(e.message);
    }
    widget.onChanged();
  }

  @override
  Widget build(BuildContext context) {
    final me = SessionScope.of(context).me!;
    final p = Palette.of(context);
    if (rows.isEmpty) return const AppCard(child: Sub('Nothing here yet. Search for a stock above, or open one and press the star.'));
    return Column(children: [
      for (final r in rows)
        Dismissible(
          key: ValueKey('wl${r['symbol']}'),
          direction: DismissDirection.endToStart,
          background: Container(alignment: Alignment.centerRight, padding: const EdgeInsets.only(right: 20), margin: const EdgeInsets.only(bottom: 10), decoration: BoxDecoration(color: p.tintBad, borderRadius: BorderRadius.circular(14)), child: Icon(Icons.delete_outline, color: p.bad)),
          onDismissed: (_) => _remove(r),
          child: _Row(r, me.vis('watch.price'), me.vis('watch.fundamental'), me.vis('watch.technical'), me.vis('watch.call')),
        ),
      const Sub('Swipe a stock left to remove it.'),
    ]);
  }
}

class _Row extends StatelessWidget {
  const _Row(this.r, this.price, this.fund, this.tech, this.call);
  final Json r;
  final bool price, fund, tech, call;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final sn = r['snapshot'] == null ? null : asMap(r['snapshot']);
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: () => openStock(context, asStr(r['symbol']) ?? ''),
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(14), border: Border.all(color: p.border)),
        child: sn == null
            ? Row(children: [Expanded(child: Text(asStr(r['symbol']) ?? '', style: const TextStyle(fontWeight: FontWeight.w700))), const Sub('Not available yet')])
            : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(asStr(r['symbol']) ?? '', style: TextStyle(fontWeight: FontWeight.w800, color: p.accent)),
                    Text(asStr(sn['name']) ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: p.muted)),
                  ])),
                  if (price) Text(money(asNum(sn['price'])), style: const TextStyle(fontWeight: FontWeight.w700)),
                ]),
                if (price) ...[
                  const SizedBox(height: 10),
                  RangeBar(low: asNum(sn['low52']), high: asNum(sn['high52']), price: asNum(sn['price']), title: '52-week range'),
                ],
                if (fund || tech || call) ...[
                  const SizedBox(height: 10),
                  Row(children: [
                    if (fund) ...[Ring(pct: asNum(sn['fund_pct']), size: 38, stroke: 4), const SizedBox(width: 6), const Sub('Fundamental'), const SizedBox(width: 14)],
                    if (tech) ...[Ring(pct: asNum(sn['tech_pct']), size: 38, stroke: 4), const SizedBox(width: 6), const Sub('Technical'), const SizedBox(width: 14)],
                    const Spacer(),
                    if (call && sn['action'] != null) CallPill(asStr(sn['action'])),
                  ]),
                ],
              ]),
      ),
    );
  }
}

Future<String?> _ask(BuildContext context, String title, String hint, {String? initial}) {
  final c = TextEditingController(text: initial);
  return showDialog<String>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(title),
      content: TextField(controller: c, autofocus: true, maxLength: 30, decoration: InputDecoration(hintText: hint)),
      actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')), TextButton(onPressed: () => Navigator.pop(ctx, c.text.trim()), child: const Text('Save'))],
    ),
  );
}
