import 'dart:async';
import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';
import '../core/json.dart';
import '../core/scope.dart';

/// Company-name or symbol search with suggestions under the box.
class StockSearch extends StatefulWidget {
  const StockSearch({super.key, required this.onPick, this.hint = 'Search by company name or symbol', this.autofocus = false});
  final ValueChanged<String> onPick;
  final String hint;
  final bool autofocus;
  @override
  State<StockSearch> createState() => _StockSearchState();
}

class _StockSearchState extends State<StockSearch> {
  final _c = TextEditingController();
  Timer? _t;
  List<Json> _hits = [];
  int _seq = 0;

  @override
  void dispose() {
    _t?.cancel();
    _c.dispose();
    super.dispose();
  }

  void _changed(String v) {
    _t?.cancel();
    final q = v.trim();
    if (q.length < 2) {
      setState(() => _hits = []);
      return;
    }
    _t = Timer(const Duration(milliseconds: 250), () async {
      final my = ++_seq;
      try {
        final r = await SessionScope.apiOf(context).get('/search', q: {'q': q, 'limit': 8});
        if (mounted && my == _seq) setState(() => _hits = asMaps(r['results']));
      } on ApiError {
        if (mounted && my == _seq) setState(() => _hits = []);
      }
    });
  }

  void _pick(String s) {
    FocusScope.of(context).unfocus();
    _c.clear();
    setState(() => _hits = []);
    widget.onPick(s.toUpperCase());
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Column(children: [
      TextField(
        controller: _c, autofocus: widget.autofocus, textInputAction: TextInputAction.search, autocorrect: false,
        decoration: InputDecoration(hintText: widget.hint, prefixIcon: const Icon(Icons.search), contentPadding: const EdgeInsets.symmetric(vertical: 14)),
        onChanged: _changed,
        onSubmitted: (v) { final s = v.trim(); if (s.isNotEmpty) _pick(_hits.isNotEmpty ? asStr(_hits.first['symbol'])! : s); },
      ),
      if (_hits.isNotEmpty)
        Container(
          margin: const EdgeInsets.only(top: 6),
          decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(12), border: Border.all(color: p.border)),
          child: Column(children: [
            for (final h in _hits)
              ListTile(
                dense: true,
                title: Text(asStr(h['symbol']) ?? '', style: const TextStyle(fontWeight: FontWeight.w700)),
                subtitle: Text(asStr(h['name']) ?? '', maxLines: 1, overflow: TextOverflow.ellipsis),
                onTap: () => _pick(asStr(h['symbol'])!),
              ),
          ]),
        ),
    ]);
  }
}
