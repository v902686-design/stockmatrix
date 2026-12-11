import 'package:flutter_test/flutter_test.dart';
import 'package:stockmatrix/core/format.dart';
import 'package:stockmatrix/widgets/charts.dart';
import 'package:stockmatrix/screens/stock.dart';

void main() {
  group('Indian number format', () {
    test('groups lakhs and crores', () {
      expect(fmt(1234567.5, 2), '12,34,567.50');
      expect(fmt(999, 0), '999');
      expect(fmt(1000, 0), '1,000');
      expect(fmt(10000000, 0), '1,00,00,000');
    });
    test('negatives and missing values', () {
      expect(fmt(-1500.25, 2), '-1,500.25');
      expect(fmt(null), 'n/a');
      expect(money(null), 'n/a');
      expect(money(2500), 'Rs 2,500.00');
      expect(fmt(-0.001, 2), '0.00');
    });
    test('signed percent', () {
      expect(signed(3.456), '+3.46%');
      expect(signed(-7), '-7.00%');
      expect(signed(null), 'n/a');
    });
  });

  group('score bands', () {
    test('66 and over is strong, 40 to 65 mixed, below 40 weak', () {
      expect(band(66).word, 'STRONG');
      expect(band(65.9).word, 'MIXED');
      expect(band(40).word, 'MIXED');
      expect(band(39.9).word, 'WEAK');
      expect(band(null).word, 'N/A');
    });
    test('call tones', () {
      expect(callTone('AVOID'), Tone.bad);
      expect(callTone('BUY on dips'), Tone.good);
      expect(callTone('WAIT'), Tone.warn);
      expect(callTone('INSUFFICIENT DATA'), Tone.muted);
      expect(callTone(null), Tone.muted);
    });
  });

  group('charts', () {
    test('shortDate', () {
      expect(shortDate('2025-11-21'), '21 Nov 25');
      expect(shortDate('nonsense'), 'nonsense');
    });
    test('pointAt maps a touch to the nearest point and stays in range', () {
      expect(pointAt(8, 308, 11), 0);
      expect(pointAt(308, 308, 11), 10);
      expect(pointAt(-50, 308, 11), 0);
      expect(pointAt(9999, 308, 11), 10);
      expect(pointAt(158, 308, 11), 5);
      expect(pointAt(10, 308, 1), 0);
    });
  });

  test('fundParts groups checks and ignores N/A', () {
    final parts = fundParts([
      {'group': 'Quality', 'status': 'PASS'},
      {'group': 'Quality', 'status': 'FAIL'},
      {'group': 'Valuation', 'status': 'PASS'},
      {'group': 'Valuation', 'status': 'N/A'},
    ]);
    expect(parts.map((e) => e.name).toList(), ['Valuation', 'Quality']);
    expect(parts[0].points, 1);
    expect(parts[0].max, 1);
    expect(parts[1].points, 1);
    expect(parts[1].max, 2);
  });
}
