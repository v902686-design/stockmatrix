// Loose JSON helpers: the API's analysis results are large and partly optional, so screens read them through these.
typedef Json = Map<String, dynamic>;

Json asMap(dynamic v) => v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};
List<dynamic> asList(dynamic v) => v is List ? v : const [];
double? asNum(dynamic v) => v is num ? v.toDouble() : (v is String ? double.tryParse(v) : null);
String? asStr(dynamic v) => v?.toString();
List<Json> asMaps(dynamic v) => asList(v).whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
List<String> asStrs(dynamic v) => asList(v).map((e) => e.toString()).toList();
List<double?> asNums(dynamic v) => asList(v).map(asNum).toList();
