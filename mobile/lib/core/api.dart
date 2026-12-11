// HTTP client for the StockMatrix API. Every call sends the session token; failures become ApiError carrying the API's code and message.
import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'json.dart';

/// Set at build time: flutter run --dart-define=API_BASE=https://stockmatrix.in
/// The default reaches a laptop's local server from the Android emulator.
const apiBase = String.fromEnvironment('API_BASE', defaultValue: 'http://10.0.2.2:8000');

class ApiError implements Exception {
  ApiError(this.status, this.code, this.message, {this.feature});
  final int status;
  final String code;
  final String message;
  final String? feature;
  @override
  String toString() => message;
}

/// Reads and writes the session token. Storage can fail on some devices, so the token also lives in memory.
class TokenStore {
  TokenStore([FlutterSecureStorage? s]) : _s = s ?? const FlutterSecureStorage();
  final FlutterSecureStorage _s;
  static const _key = 'sm_token';
  Future<String?> read() async {
    try {
      return await _s.read(key: _key);
    } catch (_) {
      return null;
    }
  }

  Future<void> write(String? t) async {
    try {
      t == null ? await _s.delete(key: _key) : await _s.write(key: _key, value: t);
    } catch (_) {/* stay signed in for this run only */}
  }
}

class Api {
  Api({http.Client? client, TokenStore? store, String? base})
      : _http = client ?? http.Client(),
        store = store ?? TokenStore(),
        _base = (base ?? apiBase) + '/api/v1';

  final http.Client _http;
  final TokenStore store;
  final String _base;
  String? token;
  String? previewRole;

  /// Called when the server answers 401 so the app can return to the sign-in screen.
  void Function()? onSignedOut;

  Future<void> load() async => token = await store.read();

  Future<void> setToken(String? t) async {
    token = t;
    await store.write(t);
  }

  Uri uri(String path, [Map<String, dynamic>? q]) {
    final params = <String, String>{};
    q?.forEach((k, v) {
      if (v != null && v.toString().isNotEmpty) params[k] = v.toString();
    });
    return Uri.parse(_base + path).replace(queryParameters: params.isEmpty ? null : params);
  }

  Map<String, String> _headers(bool json) => {
        'Accept': 'application/json',
        if (token != null) 'Authorization': 'Bearer $token',
        if (previewRole != null) 'X-Preview-Role': previewRole!,
        if (json) 'Content-Type': 'application/json',
      };

  Future<dynamic> _send(String method, String path, {Map<String, dynamic>? q, Object? body}) async {
    final req = http.Request(method, uri(path, q))..headers.addAll(_headers(body != null));
    if (body != null) req.body = jsonEncode(body);
    final http.Response res;
    try {
      res = await http.Response.fromStream(await _http.send(req).timeout(const Duration(seconds: 60)));
    } catch (_) {
      throw ApiError(0, 'network', 'The server could not be reached. Check your connection and try again.');
    }
    if (res.statusCode >= 200 && res.statusCode < 300) {
      if (res.bodyBytes.isEmpty) return <String, dynamic>{};
      return jsonDecode(utf8.decode(res.bodyBytes));
    }
    throw await _fail(res);
  }

  Future<ApiError> _fail(http.Response res) async {
    var code = 'error', message = 'Request failed (${res.statusCode}).';
    String? feature;
    try {
      final e = asMap(asMap(jsonDecode(utf8.decode(res.bodyBytes)))['error']);
      code = asStr(e['code']) ?? code;
      message = asStr(e['message']) ?? message;
      feature = asStr(e['feature']);
    } catch (_) {/* not JSON */}
    if (res.statusCode == 401 && code != 'google_rejected') {
      await setToken(null);
      onSignedOut?.call();
    }
    return ApiError(res.statusCode, code, message, feature: feature);
  }

  Future<Json> get(String path, {Map<String, dynamic>? q}) async => asMap(await _send('GET', path, q: q));
  Future<Json> post(String path, [Object? body, Map<String, dynamic>? q]) async => asMap(await _send('POST', path, q: q, body: body ?? <String, dynamic>{}));
  Future<Json> put(String path, [Object? body]) async => asMap(await _send('PUT', path, body: body ?? <String, dynamic>{}));
  Future<Json> patch(String path, Object body) async => asMap(await _send('PATCH', path, body: body));
  Future<Json> del(String path) async => asMap(await _send('DELETE', path));

  /// Raw bytes (for the PDF report).
  Future<Uint8List> bytes(String path, {Map<String, dynamic>? q}) async {
    final req = http.Request('GET', uri(path, q))..headers.addAll(_headers(false));
    final res = await http.Response.fromStream(await _http.send(req));
    if (res.statusCode != 200) throw await _fail(res);
    return res.bodyBytes;
  }
}
