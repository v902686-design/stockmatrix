import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:stockmatrix/core/api.dart';
import 'package:stockmatrix/core/session.dart';

class _MemoryStore extends TokenStore {
  String? value;
  @override
  Future<String?> read() async => value;
  @override
  Future<void> write(String? t) async => value = t;
}

http.Response _json(Object body, [int code = 200]) => http.Response(jsonEncode(body), code, headers: {'content-type': 'application/json'});

void main() {
  test('sends the token and drops empty query values', () async {
    late http.Request seen;
    final api = Api(base: 'http://x', store: _MemoryStore(), client: MockClient((r) async { seen = r; return _json({'ok': true}); }));
    await api.setToken('abc');
    await api.get('/stocks/TCS', q: {'exchange': 'NSE', 'avg_price': null, 'ai': false, 'x': ''});
    expect(seen.headers['Authorization'], 'Bearer abc');
    expect(seen.url.path, '/api/v1/stocks/TCS');
    expect(seen.url.queryParameters, {'exchange': 'NSE', 'ai': 'false'});
  });

  test('API error envelope becomes ApiError', () async {
    final api = Api(base: 'http://x', store: _MemoryStore(), client: MockClient((r) async => _json({'error': {'code': 'feature_hidden', 'message': 'Not available', 'feature': 'research.ai'}}, 403)));
    expect(() => api.get('/x'), throwsA(isA<ApiError>().having((e) => e.code, 'code', 'feature_hidden').having((e) => e.feature, 'feature', 'research.ai')));
  });

  test('401 clears the token and signals sign-out', () async {
    final store = _MemoryStore()..value = 'old';
    final api = Api(base: 'http://x', store: store, client: MockClient((r) async => _json({'error': {'code': 'unauthorized', 'message': 'Sign in again'}}, 401)));
    await api.load();
    var out = false;
    api.onSignedOut = () => out = true;
    await expectLater(api.get('/me'), throwsA(isA<ApiError>()));
    expect(api.token, isNull);
    expect(store.value, isNull);
    expect(out, isTrue);
  });

  test('a rejected Google token does not sign the person out', () async {
    final api = Api(base: 'http://x', store: _MemoryStore(), client: MockClient((r) async => _json({'error': {'code': 'google_rejected', 'message': 'Google did not accept it'}}, 401)));
    var out = false;
    api.onSignedOut = () => out = true;
    await expectLater(api.post('/auth/google', {'id_token': 'bad'}), throwsA(isA<ApiError>()));
    expect(out, isFalse);
  });

  test('network failure gives a plain message', () async {
    final api = Api(base: 'http://x', store: _MemoryStore(), client: MockClient((r) async => throw Exception('down')));
    expect(() => api.get('/x'), throwsA(isA<ApiError>().having((e) => e.code, 'code', 'network')));
  });

  test('Me reads the role flags', () {
    final me = Me({'user': {'name': 'A'}, 'advisory': false, 'hidden': ['research.chart'], 'nav': ['Market'], 'read_guide': null});
    expect(me.advisory, isFalse);
    expect(me.vis('research.chart'), isFalse);
    expect(me.vis('research.call'), isTrue);
    expect(me.readGuide, isNull);
  });
}
