// Hand-drawn charts. Touch behaviour on the price chart:
//   drag a finger along it       -> tooltip with the date, price and both averages
//   press and hold, then drag    -> measures the % change from the first point to where you stop
import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/format.dart';
import '../core/json.dart';
import 'common.dart';

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/// "2025-11-21" -> "21 Nov 25". Anything unexpected is returned unchanged.
String shortDate(String iso) {
  final p = iso.split('-');
  if (p.length < 3) return iso;
  final m = int.tryParse(p[1]);
  if (m == null || m < 1 || m > 12) return iso;
  final d = p[2].length > 2 ? p[2].substring(0, 2) : p[2];
  return '$d ${_months[m - 1]} ${p[0].length == 4 ? p[0].substring(2) : p[0]}';
}

/// Index of the point under a touch at [dx], for a plot that spans [left, width - right].
int pointAt(double dx, double width, int n, {double left = 8, double right = 8}) {
  if (n <= 1) return 0;
  final span = math.max(1.0, width - left - right);
  return ((dx - left) / span * (n - 1)).round().clamp(0, n - 1);
}

class PriceChart extends StatefulWidget {
  const PriceChart({super.key, required this.chart});
  final Json chart;
  @override
  State<PriceChart> createState() => _PriceChartState();
}

class _PriceChartState extends State<PriceChart> {
  int? hover, a, b;

  @override
  void didUpdateWidget(PriceChart old) {
    super.didUpdateWidget(old);
    if (old.chart != widget.chart) hover = a = b = null;
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final dates = asStrs(widget.chart['dates']);
    final close = asNums(widget.chart['close']);
    if (dates.length < 2 || close.length != dates.length) return const Sub('Not enough price history to draw a chart.');
    final sma50 = asNums(widget.chart['sma50']), sma200 = asNums(widget.chart['sma200']);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      LayoutBuilder(builder: (context, box) {
        final w = box.maxWidth;
        int at(Offset o) => pointAt(o.dx, w, dates.length, left: 8, right: 8);
        return GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: (d) => setState(() { a = b = null; hover = at(d.localPosition); }),
          onHorizontalDragStart: (d) => setState(() { a = b = null; hover = at(d.localPosition); }),
          onHorizontalDragUpdate: (d) => setState(() => hover = at(d.localPosition)),
          onLongPressStart: (d) => setState(() { hover = null; a = b = at(d.localPosition); }),
          onLongPressMoveUpdate: (d) => setState(() => b = at(d.localPosition)),
          child: SizedBox(
            height: 230, width: w,
            child: CustomPaint(painter: _PricePainter(p: p, dates: dates, close: close, sma50: sma50, sma200: sma200, hover: hover, a: a, b: b)),
          ),
        );
      }),
      const SizedBox(height: 6),
      Wrap(spacing: 14, runSpacing: 4, children: [
        _Key(p.accent, 'Price'), _Key(p.accent2, '50-day average'), _Key(p.warn, '200-day average'),
      ]),
      const SizedBox(height: 4),
      const Sub('Drag along the line to see prices. Press and hold, then drag, to see the % change between two points.'),
    ]);
  }
}

class _Key extends StatelessWidget {
  const _Key(this.c, this.t);
  final Color c;
  final String t;
  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(width: 14, height: 3, color: c), const SizedBox(width: 6), Sub(t),
      ]);
}

class _PricePainter extends CustomPainter {
  _PricePainter({required this.p, required this.dates, required this.close, required this.sma50, required this.sma200, this.hover, this.a, this.b});
  final Palette p;
  final List<String> dates;
  final List<double?> close, sma50, sma200;
  final int? hover, a, b;

  static const left = 8.0, right = 8.0, top = 12.0, bottom = 22.0;

  void _text(Canvas c, String s, Offset at, {Color? color, double size = 11, bool bold = false, TextAlign align = TextAlign.left, double? maxWidth}) {
    final tp = TextPainter(
      text: TextSpan(text: s, style: TextStyle(color: color ?? p.muted, fontSize: size, fontWeight: bold ? FontWeight.w700 : FontWeight.w400)),
      textAlign: align, textDirection: TextDirection.ltr,
    )..layout(maxWidth: maxWidth ?? double.infinity);
    final dx = align == TextAlign.center ? at.dx - tp.width / 2 : (align == TextAlign.right ? at.dx - tp.width : at.dx);
    tp.paint(c, Offset(dx, at.dy));
  }

  @override
  void paint(Canvas canvas, Size size) {
    final n = dates.length;
    final all = <double>[...close.whereType<double>(), ...sma50.whereType<double>(), ...sma200.whereType<double>()];
    if (all.isEmpty) return;
    var lo = all.reduce(math.min), hi = all.reduce(math.max);
    if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
    final pad = (hi - lo) * .05;
    lo -= pad; hi += pad;
    final w = size.width - left - right, h = size.height - top - bottom;
    double x(int i) => left + (n == 1 ? 0 : i / (n - 1) * w);
    double y(double v) => top + (hi - v) / (hi - lo) * h;

    final grid = Paint()..color = p.row..strokeWidth = 1;
    for (var g = 0; g <= 3; g++) {
      final gy = top + h * g / 3;
      canvas.drawLine(Offset(left, gy), Offset(size.width - right, gy), grid);
      _text(canvas, fmt(hi - (hi - lo) * g / 3, 0), Offset(left + 2, gy - 13));
    }
    for (final i in {0, n ~/ 2, n - 1}) {
      _text(canvas, shortDate(dates[i]), Offset(x(i), size.height - 16), align: i == 0 ? TextAlign.left : (i == n - 1 ? TextAlign.right : TextAlign.center));
    }

    void line(List<double?> v, Color c, double sw) {
      final path = Path();
      var pen = false;
      for (var i = 0; i < n && i < v.length; i++) {
        final val = v[i];
        if (val == null) { pen = false; continue; }
        pen ? path.lineTo(x(i), y(val)) : path.moveTo(x(i), y(val));
        pen = true;
      }
      canvas.drawPath(path, Paint()..style = PaintingStyle.stroke..strokeWidth = sw..color = c..strokeJoin = StrokeJoin.round);
    }

    line(sma200, p.warn, 1.4);
    line(sma50, p.accent2, 1.4);
    line(close, p.accent, 2);

    double? px(int i) => i < close.length ? close[i] : null;

    if (hover != null && hover! < n) {
      final i = hover!, cx = x(i);
      canvas.drawLine(Offset(cx, top), Offset(cx, top + h), Paint()..color = p.muted.withOpacity(.6)..strokeWidth = 1);
      final cv = px(i);
      if (cv != null) canvas.drawCircle(Offset(cx, y(cv)), 4, Paint()..color = p.accent);
      final lines = <String>[shortDate(dates[i]), 'Price  ${money(cv)}'];
      if (i < sma50.length && sma50[i] != null) lines.add('50-day  ${money(sma50[i])}');
      if (i < sma200.length && sma200[i] != null) lines.add('200-day  ${money(sma200[i])}');
      _tip(canvas, size, lines, cx);
    }

    if (a != null && b != null && a! < n && b! < n) {
      final va = px(a!), vb = px(b!);
      if (va != null && vb != null && va != 0) {
        final pct = (vb / va - 1) * 100;
        final tone = pct > 0 ? p.good : (pct < 0 ? p.bad : p.muted);
        final ax = x(a!), bx = x(b!);
        canvas.drawLine(Offset(ax, y(va)), Offset(bx, y(vb)), Paint()..color = tone..strokeWidth = 2);
        for (final pt in [Offset(ax, y(va)), Offset(bx, y(vb))]) {
          canvas.drawCircle(pt, 5, Paint()..color = tone);
          canvas.drawCircle(pt, 5, Paint()..style = PaintingStyle.stroke..strokeWidth = 2..color = p.card);
        }
        final label = '${signed(pct, 1)}   ${shortDate(dates[a!])} → ${shortDate(dates[b!])}';
        final tp = TextPainter(text: TextSpan(text: label, style: TextStyle(color: p.onAccent, fontSize: 12, fontWeight: FontWeight.w700)), textDirection: TextDirection.ltr)..layout();
        final bw = tp.width + 16, bx0 = ((ax + bx) / 2 - bw / 2).clamp(0.0, math.max(0.0, size.width - bw));
        final rr = RRect.fromRectAndRadius(Rect.fromLTWH(bx0, 0, bw, 24), const Radius.circular(12));
        canvas.drawRRect(rr, Paint()..color = tone);
        tp.paint(canvas, Offset(bx0 + 8, 5));
      }
    }
  }

  void _tip(Canvas canvas, Size size, List<String> lines, double cx) {
    final tp = TextPainter(
      text: TextSpan(children: [for (var k = 0; k < lines.length; k++) TextSpan(text: lines[k] + (k < lines.length - 1 ? '\n' : ''), style: TextStyle(color: p.text, fontSize: 11.5, fontWeight: k == 0 ? FontWeight.w700 : FontWeight.w500))]),
      textDirection: TextDirection.ltr,
    )..layout();
    final bw = tp.width + 16, bh = tp.height + 12;
    final onRight = cx < size.width / 2;
    final bx = onRight ? cx + 10 : cx - 10 - bw;
    final rect = Rect.fromLTWH(bx.clamp(0.0, math.max(0.0, size.width - bw)), top + 4, bw, bh);
    canvas.drawRRect(RRect.fromRectAndRadius(rect, const Radius.circular(8)), Paint()..color = p.card);
    canvas.drawRRect(RRect.fromRectAndRadius(rect, const Radius.circular(8)), Paint()..style = PaintingStyle.stroke..color = p.border);
    tp.paint(canvas, Offset(rect.left + 8, rect.top + 6));
  }

  @override
  bool shouldRepaint(_PricePainter o) => o.hover != hover || o.a != a || o.b != b || o.close != close || o.p != p;
}

/// Revenue and net profit as grouped bars. Tap a group for the exact numbers and the net margin.
class ResultsChart extends StatefulWidget {
  const ResultsChart({super.key, required this.title, required this.labels, required this.revenue, required this.profit});
  final String title;
  final List<String> labels;
  final List<double?> revenue, profit;
  @override
  State<ResultsChart> createState() => _ResultsChartState();
}

class _ResultsChartState extends State<ResultsChart> {
  int? sel;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final n = widget.labels.length;
    if (n == 0) return const SizedBox.shrink();
    String cell(double? v) => v == null ? 'n/a' : fmt(v, 0);
    final i = sel != null && sel! < n ? sel! : null;
    return AppCard(
      title: widget.title, sub: 'Rs crore · tap a bar for details',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        LayoutBuilder(builder: (c, box) => GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: (d) => setState(() => sel = (d.localPosition.dx / box.maxWidth * n).floor().clamp(0, n - 1)),
          child: SizedBox(height: 190, width: box.maxWidth, child: CustomPaint(painter: _BarsPainter(p, widget.labels, widget.revenue, widget.profit, i))),
        )),
        const SizedBox(height: 6),
        Wrap(spacing: 14, children: [_Key(p.accent2, 'Revenue'), _Key(p.accent, 'Net profit')]),
        if (i != null) ...[
          const SizedBox(height: 8),
          KeyValue(widget.labels[i], '', divider: false),
          KeyValue('Revenue', cell(widget.revenue[i])),
          KeyValue('Net profit', cell(widget.profit[i])),
          if (widget.revenue[i] != null && widget.profit[i] != null && widget.revenue[i] != 0)
            KeyValue('Net margin', '${(widget.profit[i]! / widget.revenue[i]! * 100).toStringAsFixed(1)}%'),
        ],
      ]),
    );
  }
}

class _BarsPainter extends CustomPainter {
  _BarsPainter(this.p, this.labels, this.rev, this.prof, this.sel);
  final Palette p;
  final List<String> labels;
  final List<double?> rev, prof;
  final int? sel;

  String _compact(double v) => v.abs() >= 10000 ? '${(v / 1000).toStringAsFixed(0)}k' : (v.abs() >= 1000 ? '${(v / 1000).toStringAsFixed(1)}k' : v.round().toString());

  @override
  void paint(Canvas canvas, Size size) {
    final n = labels.length;
    const top = 18.0, bottom = 24.0;
    final vals = [...rev, ...prof].map((e) => e ?? 0.0).toList();
    final hi = math.max(1.0, vals.reduce(math.max)), lo = math.min(0.0, vals.reduce(math.min)), span = hi - lo;
    double y(double v) => top + (hi - v) / span * (size.height - top - bottom);
    final y0 = y(0), step = size.width / n, bw = math.max(6.0, math.min(26.0, step / 2 - 3));
    canvas.drawLine(Offset(0, y0), Offset(size.width, y0), Paint()..color = p.border);
    void text(String s, Offset at, {double fs = 10, Color? c}) {
      final tp = TextPainter(text: TextSpan(text: s, style: TextStyle(fontSize: fs, color: c ?? p.muted)), textDirection: TextDirection.ltr)..layout();
      tp.paint(canvas, Offset(at.dx - tp.width / 2, at.dy));
    }
    for (var i = 0; i < n; i++) {
      final cx = i * step + step / 2;
      if (sel == i) canvas.drawRect(Rect.fromLTWH(i * step, 0, step, size.height - bottom + 4), Paint()..color = p.tintMuted);
      void bar(double? v, double off, Color col) {
        if (v == null) return;
        final h = math.max(1.0, (y(v) - y0).abs()), up = v >= 0, x0 = cx + off;
        canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromLTWH(x0, up ? y0 - h : y0, bw, h), const Radius.circular(3)), Paint()..color = col);
        if (n <= 8) text(_compact(v), Offset(x0 + bw / 2, up ? y0 - h - 13 : y0 + h + 2), c: p.text);
      }
      bar(rev[i], -bw - 1, p.accent2);
      bar(prof[i], 1, p.accent);
      text(labels[i], Offset(cx, size.height - 16));
    }
  }

  @override
  bool shouldRepaint(_BarsPainter o) => o.sel != sel || o.labels != labels || o.p != p;
}

/// Horizontal bars for a list of name / % moves, such as sector performance.
class MoveBars extends StatelessWidget {
  const MoveBars(this.rows, {super.key});
  final List<({String name, double pct})> rows;
  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final mx = rows.fold<double>(0.01, (m, r) => math.max(m, r.pct.abs()));
    return Column(children: [
      for (final r in rows)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(children: [
            SizedBox(width: 110, child: Text(r.name, style: const TextStyle(fontSize: 13), overflow: TextOverflow.ellipsis)),
            Expanded(child: Align(
              alignment: Alignment.centerLeft,
              child: FractionallySizedBox(widthFactor: math.max(.02, r.pct.abs() / mx), child: Container(height: 12, decoration: BoxDecoration(color: p.tone(moveTone(r.pct)), borderRadius: BorderRadius.circular(6)))),
            )),
            SizedBox(width: 62, child: Text(signed(r.pct), textAlign: TextAlign.right, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: p.tone(moveTone(r.pct))))),
          ]),
        ),
    ]);
  }
}
