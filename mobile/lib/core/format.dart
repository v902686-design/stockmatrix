// Number and wording helpers shared by every screen. They mirror web/src/format.ts so both apps read the same.
import 'package:flutter/material.dart';

String _indian(String digits) {
  if (digits.length <= 3) return digits;
  final tail = digits.substring(digits.length - 3);
  var rest = digits.substring(0, digits.length - 3);
  final parts = <String>[];
  while (rest.length > 2) {
    parts.insert(0, rest.substring(rest.length - 2));
    rest = rest.substring(0, rest.length - 2);
  }
  if (rest.isNotEmpty) parts.insert(0, rest);
  return '${parts.join(',')},$tail';
}

/// 1234567.5 -> "12,34,567.50" with [d] decimals; null -> "n/a".
String fmt(double? x, [int d = 1]) {
  if (x == null || x.isNaN || x.isInfinite) return 'n/a';
  final s = x.abs().toStringAsFixed(d);
  final dot = s.indexOf('.');
  final whole = dot < 0 ? s : s.substring(0, dot);
  final frac = dot < 0 ? '' : s.substring(dot);
  final neg = x < 0 && s.replaceAll(RegExp(r'[0.]'), '').isNotEmpty;
  return '${neg ? '-' : ''}${_indian(whole)}$frac';
}

String money(double? x) => x == null ? 'n/a' : 'Rs ${fmt(x, 2)}';
String crore(double? x) => x == null ? 'n/a' : 'Rs ${fmt(x, 0)} Cr';

String signed(double? x, [int d = 2, String suffix = '%']) {
  if (x == null || x.isNaN) return 'n/a';
  return '${x >= 0 ? '+' : ''}${x.toStringAsFixed(d)}$suffix';
}

enum Tone { good, warn, bad, muted }

class Band {
  const Band(this.tone, this.word);
  final Tone tone;
  final String word;
}

/// One rule for every 0-100 score: 66+ strong, 40-65 mixed, below 40 weak.
Band band(double? pct) {
  if (pct == null) return const Band(Tone.muted, 'N/A');
  if (pct >= 66) return const Band(Tone.good, 'STRONG');
  if (pct >= 40) return const Band(Tone.warn, 'MIXED');
  return const Band(Tone.bad, 'WEAK');
}

Tone callTone(String? action) {
  final a = (action ?? '').toUpperCase();
  if (a.isEmpty || a.contains('INSUFFICIENT') || a.contains('NO CALL')) return Tone.muted;
  if (a.contains('AVOID')) return Tone.bad;
  if (a.contains('BUY') || a.contains('ACCUMULATE')) return Tone.good;
  return Tone.warn;
}

Tone moveTone(double? pct) => pct == null ? Tone.muted : (pct > 0 ? Tone.good : (pct < 0 ? Tone.bad : Tone.muted));

/// Colours follow web/src/styles.css tokens, one set per theme.
class Palette {
  const Palette({required this.bg, required this.card, required this.border, required this.text, required this.muted, required this.accent,
      required this.onAccent, required this.good, required this.warn, required this.bad, required this.row, required this.accent2,
      required this.tintGood, required this.tintWarn, required this.tintBad, required this.tintMuted});
  final Color bg, card, border, text, muted, accent, onAccent, good, warn, bad, row, accent2, tintGood, tintWarn, tintBad, tintMuted;

  static const light = Palette(bg: Color(0xFFF6F8FC), card: Color(0xFFFFFFFF), border: Color(0xFFD7DFEC), text: Color(0xFF0F172A), muted: Color(0xFF4B5A75),
      accent: Color(0xFF0F766E), onAccent: Color(0xFFFFFFFF), good: Color(0xFF047857), warn: Color(0xFFB45309), bad: Color(0xFFB91C1C), row: Color(0xFFE6ECF5),
      accent2: Color(0xFF4338CA), tintGood: Color(0xFFE3F5EE), tintWarn: Color(0xFFFCF1DE), tintBad: Color(0xFFFBE7E7), tintMuted: Color(0xFFEEF1F6));
  static const dark = Palette(bg: Color(0xFF0B1220), card: Color(0xFF121A2B), border: Color(0xFF223049), text: Color(0xFFE6EDF7), muted: Color(0xFF9AA8C2),
      accent: Color(0xFF2DD4BF), onAccent: Color(0xFF04201C), good: Color(0xFF34D399), warn: Color(0xFFF5B544), bad: Color(0xFFF87171), row: Color(0xFF1B263B),
      accent2: Color(0xFF8AA4FF), tintGood: Color(0xFF10281F), tintWarn: Color(0xFF2C2412), tintBad: Color(0xFF2D1717), tintMuted: Color(0xFF18233A));

  static Palette of(BuildContext c) => Theme.of(c).brightness == Brightness.dark ? dark : light;

  Color tone(Tone t) => switch (t) { Tone.good => good, Tone.warn => warn, Tone.bad => bad, Tone.muted => muted };
  Color tint(Tone t) => switch (t) { Tone.good => tintGood, Tone.warn => tintWarn, Tone.bad => tintBad, Tone.muted => tintMuted };
}
