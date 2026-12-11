// Who is signed in, what the server says they can see, and the sign-in / consent / sign-out actions.
import 'package:flutter/foundation.dart';
import 'api.dart';
import 'json.dart';

class Me {
  Me(this.j);
  final Json j;
  Json get user => asMap(j['user']);
  String get name => asStr(user['name']) ?? 'You';
  String? get email => asStr(user['email']);
  String get provider => asStr(user['provider']) ?? '';
  String get roleLabel => asStr(j['role_label']) ?? '';
  bool get consent => j['consent'] == true;
  bool get isAdmin => j['is_admin'] == true;

  /// Premium and Admin read Strong / Mixed / Weak words and calls; Standard accounts read neutral wording.
  bool get advisory => j['advisory'] != false;
  Set<String> get hidden => asStrs(j['hidden']).toSet();
  List<String> get nav => asStrs(j['nav']);
  List<String> get popular => asStrs(j['popular']);
  List<String>? get readGuide => j['read_guide'] == null ? null : asStrs(j['read_guide']);
  int get watchlistMax => asNum(j['watchlist_max'])?.toInt() ?? 25;
  Json get usage => asMap(j['usage']);
  bool vis(String id) => !hidden.contains(id);
}

class Session extends ChangeNotifier {
  Session(this.api) {
    api.onSignedOut = () {
      me = null;
      notifyListeners();
    };
  }
  final Api api;
  Json? config;
  Me? me;
  bool loading = true;
  String? error;

  List<String> get googleClientIds => asStrs(asMap(config?['auth'])['google_client_ids']);
  bool get devAuth => asMap(config?['auth'])['dev'] == true;
  Json get brand => asMap(config?['brand']);
  Json get disclaimer => asMap(config?['disclaimer']);
  String get disclaimerText => asStr(disclaimer['full']) ?? '';

  /// Loads the public config, then the signed-in user if a token was saved.
  Future<void> start() async {
    loading = true;
    error = null;
    notifyListeners();
    try {
      await api.load();
      config = await api.get('/config');
      await refresh();
    } on ApiError catch (e) {
      error = e.message;
    } catch (e) {
      error = 'Something went wrong while starting the app.';
    }
    loading = false;
    notifyListeners();
  }

  Future<void> refresh() async {
    if (api.token == null) {
      me = null;
    } else {
      try {
        me = Me(await api.get('/me'));
      } on ApiError catch (e) {
        if (e.status == 401) {
          me = null;
        } else {
          rethrow;
        }
      }
    }
    notifyListeners();
  }

  Future<void> signInWithGoogle(String idToken) async {
    final r = await api.post('/auth/google', {'id_token': idToken});
    await api.setToken(asStr(r['token']));
    await refresh();
  }

  Future<void> devSignIn() async {
    final r = await api.post('/auth/dev');
    await api.setToken(asStr(r['token']));
    await refresh();
  }

  Future<void> acceptTerms() async {
    await api.post('/me/consent');
    await refresh();
  }

  Future<void> signOut() async {
    await api.setToken(null);
    api.previewRole = null;
    me = null;
    notifyListeners();
  }
}
