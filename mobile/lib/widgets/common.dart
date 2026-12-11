import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/api.dart';
import '../core/format.dart';

/// Rounded card with an optional title, sub-line and trailing widget.
class AppCard extends StatelessWidget {
  const AppCard({super.key, this.title, this.sub, this.trailing, this.accent, required this.child});
  final String? title, sub;
  final Widget? trailing;
  final Color? accent;
  final Widget child;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(14), border: Border.all(color: accent ?? p.border)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (title != null)
          Row(children: [
            Expanded(child: Text(title!, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700))),
            if (trailing != null) trailing!,
          ]),
        if (sub != null) Padding(padding: const EdgeInsets.only(top: 2), child: Text(sub!, style: TextStyle(fontSize: 13, color: p.muted))),
        if (title != null || sub != null) const SizedBox(height: 10),
        child,
      ]),
    );
  }
}

class Sub extends StatelessWidget {
  const Sub(this.text, {super.key, this.align});
  final String text;
  final TextAlign? align;
  @override
  Widget build(BuildContext context) => Text(text, textAlign: align, style: TextStyle(fontSize: 13, color: Palette.of(context).muted));
}

class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.tone = Tone.warn, this.title, this.icon});
  final String text;
  final String? title, icon;
  final Tone tone;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: p.tint(tone), borderRadius: BorderRadius.circular(12), border: Border.all(color: p.tone(tone).withOpacity(.4))),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (icon != null) Padding(padding: const EdgeInsets.only(right: 10), child: Text(icon!, style: const TextStyle(fontSize: 20))),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (title != null) Text(title!, style: TextStyle(fontWeight: FontWeight.w700, color: p.tone(tone))),
          Text(text, style: const TextStyle(fontSize: 14)),
        ])),
      ]),
    );
  }
}

class ErrorNote extends StatelessWidget {
  const ErrorNote(this.error, {super.key, this.retry});
  final Object error;
  final VoidCallback? retry;
  @override
  Widget build(BuildContext context) => Column(children: [
        Notice(error is ApiError ? (error as ApiError).message : 'Something went wrong. Please try again.', tone: Tone.bad),
        if (retry != null) OutlinedButton(onPressed: retry, child: const Text('Try again')),
      ]);
}

class Skeleton extends StatelessWidget {
  const Skeleton({super.key, this.rows = 3});
  final int rows;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Column(children: [
      for (var i = 0; i < rows; i++)
        Container(
          height: i == 0 ? 28 : 18,
          width: double.infinity,
          margin: EdgeInsets.only(bottom: 12, right: 40.0 * i),
          decoration: BoxDecoration(color: p.row, borderRadius: BorderRadius.circular(8)),
        ),
    ]);
  }
}

/// Runs an async call and rebuilds with the result; [reload] re-runs it (pull to refresh, retry).
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.rows = 4});
  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final int rows;
  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  late Future<T> _f = widget.load();
  Future<void> _reload() async {
    final f = widget.load();
    setState(() => _f = f);
    try {
      await f;
    } catch (_) {/* shown by the builder */}
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<T>(
        future: _f,
        builder: (c, s) {
          if (s.connectionState != ConnectionState.done) return Padding(padding: const EdgeInsets.all(16), child: Skeleton(rows: widget.rows));
          if (s.hasError) return Padding(padding: const EdgeInsets.all(16), child: ErrorNote(s.error!, retry: _reload));
          return widget.builder(c, s.data as T, _reload);
        },
      );
}

class Tile extends StatelessWidget {
  const Tile({super.key, required this.label, required this.value, this.sub, this.tone});
  final String label, value;
  final String? sub;
  final Tone? tone;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(12), border: Border.all(color: p.border)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Text(label, style: TextStyle(fontSize: 12, color: p.muted)),
        const SizedBox(height: 2),
        Text(value, style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: tone == null ? p.text : p.tone(tone!))),
        if (sub != null) Text(sub!, style: TextStyle(fontSize: 12, color: p.muted)),
      ]),
    );
  }
}

/// Lays tiles out two per row.
class TileGrid extends StatelessWidget {
  const TileGrid(this.tiles, {super.key});
  final List<Widget> tiles;
  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (var i = 0; i < tiles.length; i += 2) {
      rows.add(Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: tiles[i]),
          const SizedBox(width: 10),
          Expanded(child: i + 1 < tiles.length ? tiles[i + 1] : const SizedBox()),
        ])),
      ));
    }
    return Column(children: rows);
  }
}

class KeyValue extends StatelessWidget {
  const KeyValue(this.k, this.v, {super.key, this.tone, this.divider = true});
  final String k, v;
  final Tone? tone;
  final bool divider;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 8),
      decoration: BoxDecoration(border: divider ? Border(top: BorderSide(color: p.row)) : null),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: Text(k, style: TextStyle(color: p.muted))),
        const SizedBox(width: 12),
        Flexible(child: Text(v, textAlign: TextAlign.right, style: TextStyle(fontWeight: FontWeight.w700, color: tone == null ? p.text : p.tone(tone!)))),
      ]),
    );
  }
}

/// Circular 0-100 score, coloured by band. Same look as the web rings.
class Ring extends StatelessWidget {
  const Ring({super.key, required this.pct, this.size = 44, this.stroke = 5});
  final double? pct;
  final double size, stroke;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final b = band(pct);
    return Semantics(
      label: pct == null ? 'Score not available' : 'Score ${pct!.round()} out of 100',
      child: SizedBox(
        width: size, height: size,
        child: CustomPaint(
          painter: _RingPainter(pct: pct, stroke: stroke, track: p.row, color: p.tone(b.tone)),
          child: Center(child: Text(pct == null ? '–' : '${pct!.round()}', style: TextStyle(fontSize: size * .3, fontWeight: FontWeight.w800))),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter({required this.pct, required this.stroke, required this.track, required this.color});
  final double? pct;
  final double stroke;
  final Color track, color;
  @override
  void paint(Canvas canvas, Size size) {
    final r = (size.width - stroke) / 2, c = size.center(Offset.zero);
    final base = Paint()..style = PaintingStyle.stroke..strokeWidth = stroke..color = track;
    canvas.drawCircle(c, r, base);
    if (pct == null) return;
    final v = pct!.clamp(0, 100) / 100;
    final arc = Paint()..style = PaintingStyle.stroke..strokeWidth = stroke..strokeCap = StrokeCap.round..color = color;
    canvas.drawArc(Rect.fromCircle(center: c, radius: r), -math.pi / 2, 2 * math.pi * v, false, arc);
  }

  @override
  bool shouldRepaint(_RingPainter o) => o.pct != pct || o.color != color || o.track != track;
}

class CallPill extends StatelessWidget {
  const CallPill(this.action, {super.key});
  final String? action;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final t = callTone(action);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: p.tint(t), borderRadius: BorderRadius.circular(20), border: Border.all(color: p.tone(t).withOpacity(.5))),
      child: Text(action ?? 'No call', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: p.tone(t))),
    );
  }
}

/// Scrollable row of section chips.
class SegTabs extends StatelessWidget {
  const SegTabs({super.key, required this.items, required this.value, required this.onChanged});
  final List<String> items;
  final String value;
  final ValueChanged<String> onChanged;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return SizedBox(
      height: 44,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: items.length,
        separatorBuilder: (_, __) => const SizedBox(width: 8),
        itemBuilder: (c, i) {
          final on = items[i] == value;
          return ChoiceChip(
            label: Text(items[i]),
            selected: on,
            onSelected: (_) => onChanged(items[i]),
            selectedColor: p.accent,
            labelStyle: TextStyle(fontWeight: FontWeight.w600, color: on ? p.onAccent : p.text),
            backgroundColor: p.card,
            side: BorderSide(color: on ? p.accent : p.border),
            showCheckmark: false,
          );
        },
      ),
    );
  }
}

/// Score with its sub-scores as small coloured meters.
class ScorePanel extends StatelessWidget {
  const ScorePanel({super.key, required this.title, required this.pct, required this.parts, this.note, this.words = true, this.onOpen});
  final String title;
  final double? pct;
  final List<({String name, double points, double max})> parts;
  final String? note;
  final bool words;
  final VoidCallback? onOpen;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final b = band(pct);
    return AppCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Ring(pct: pct, size: 64, stroke: 7),
          const SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
            if (words) Text(b.word, style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: p.tone(b.tone))),
          ])),
        ]),
        const SizedBox(height: 10),
        for (final s in parts) _Meter(name: s.name, points: s.points, max: s.max),
        if (note != null) Padding(padding: const EdgeInsets.only(top: 4), child: Sub(note!)),
        if (onOpen != null) TextButton(onPressed: onOpen, child: const Text('Open full analysis →')),
      ]),
    );
  }
}

class _Meter extends StatelessWidget {
  const _Meter({required this.name, required this.points, required this.max});
  final String name;
  final double points, max;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final v = max > 0 ? (points / max).clamp(0.0, 1.0) : 0.0;
    final c = p.tone(band(v * 100).tone);
    String r(double x) => (x * 10).round() % 10 == 0 ? '${x.round()}' : x.toStringAsFixed(1);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(children: [
        SizedBox(width: 92, child: Text(name, style: const TextStyle(fontSize: 13), overflow: TextOverflow.ellipsis)),
        Expanded(child: ClipRRect(borderRadius: BorderRadius.circular(5), child: LinearProgressIndicator(value: v, minHeight: 9, backgroundColor: p.row, color: c))),
        SizedBox(width: 56, child: Text('${r(points)}/${r(max)}', textAlign: TextAlign.right, style: TextStyle(fontSize: 12, color: p.muted))),
      ]),
    );
  }
}

class StatusDot extends StatelessWidget {
  const StatusDot(this.status, {super.key});
  final String status;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final (Color c, String s) = switch (status) {
      'PASS' => (p.good, '✓'),
      'PART' => (p.warn, '~'),
      'FAIL' => (p.bad, '✕'),
      _ => (p.muted, '–'),
    };
    return Container(
      width: 22, height: 22, alignment: Alignment.center,
      decoration: BoxDecoration(color: c.withOpacity(.15), shape: BoxShape.circle),
      child: Text(s, style: TextStyle(color: c, fontWeight: FontWeight.w800, fontSize: 12)),
    );
  }
}

class CheckRow extends StatelessWidget {
  const CheckRow({super.key, required this.name, required this.status, this.rule, this.value});
  final String name, status;
  final String? rule, value;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 8),
      decoration: BoxDecoration(border: Border(top: BorderSide(color: p.row))),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        StatusDot(status),
        const SizedBox(width: 10),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(name, style: const TextStyle(fontWeight: FontWeight.w600)),
          if (rule != null && rule!.isNotEmpty) Text(rule!, style: TextStyle(fontSize: 12, color: p.muted)),
        ])),
        const SizedBox(width: 8),
        ConstrainedBox(constraints: const BoxConstraints(maxWidth: 110), child: Text(value ?? 'n/a', textAlign: TextAlign.right, style: const TextStyle(fontWeight: FontWeight.w600))),
      ]),
    );
  }
}

class StatusLegend extends StatelessWidget {
  const StatusLegend({super.key});
  @override
  Widget build(BuildContext context) => const Padding(
        padding: EdgeInsets.only(bottom: 12),
        child: Wrap(spacing: 14, runSpacing: 4, children: [
          _L('PASS', 'Met'), _L('PART', 'Partly met'), _L('FAIL', 'Not met'), _L('N/A', 'No data'),
        ]),
      );
}

class _L extends StatelessWidget {
  const _L(this.s, this.t);
  final String s, t;
  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [StatusDot(s), const SizedBox(width: 6), Sub(t)]);
}

/// 52-week range as a low-to-high gradient bar with a marker at today's price.
class RangeBar extends StatelessWidget {
  const RangeBar({super.key, required this.low, required this.high, required this.price, this.title = '52-week range (closing prices)'});
  final double? low, high, price;
  final String title;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    if (low == null || high == null || price == null || high! <= low!) return const SizedBox.shrink();
    final pos = ((price! - low!) / (high! - low!)).clamp(0.0, 1.0);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Sub(title),
      const SizedBox(height: 8),
      LayoutBuilder(builder: (c, box) => SizedBox(
        height: 14,
        child: Stack(clipBehavior: Clip.none, children: [
          Positioned.fill(child: DecoratedBox(decoration: BoxDecoration(borderRadius: BorderRadius.circular(7), gradient: LinearGradient(colors: [p.bad, p.warn, p.good])))),
          Positioned(left: (box.maxWidth - 5) * pos, top: -3, child: Container(width: 5, height: 20, decoration: BoxDecoration(color: p.text, borderRadius: BorderRadius.circular(3), border: Border.all(color: p.card)))),
        ]),
      )),
      const SizedBox(height: 6),
      Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
        Sub('Rs ${fmt(low, 0)}'), Sub('${(pos * 100).round()}% of range'), Sub('Rs ${fmt(high, 0)}'),
      ]),
    ]);
  }
}
