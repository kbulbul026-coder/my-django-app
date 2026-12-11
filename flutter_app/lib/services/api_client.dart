import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../config/app_config.dart';
import '../models/rental_models.dart';

class ApiException implements Exception {
  final int statusCode;
  final String message;

  ApiException(this.statusCode, this.message);

  @override
  String toString() => message;
}

class ApiClient {
  static const _kBaseUrlKey = 'api_base_url';
  static const _kAccessTokenKey = 'jwt_access_token';
  static const _kRefreshTokenKey = 'jwt_refresh_token';
  static const _kUserJsonKey = 'auth_user_json';

  final http.Client _http;
  String _baseUrl = AppConfig.defaultBaseUrl;
  String? _accessToken;
  String? _refreshToken;
  UserProfile? _currentUser;

  ApiClient({http.Client? httpClient}) : _http = httpClient ?? http.Client();

  String get baseUrl => _baseUrl;
  UserProfile? get currentUser => _currentUser;
  bool get isAuthenticated => _accessToken != null && _accessToken!.isNotEmpty;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    _baseUrl = AppConfig.normalizeBaseUrl(prefs.getString(_kBaseUrlKey) ?? AppConfig.defaultBaseUrl);
    _accessToken = prefs.getString(_kAccessTokenKey);
    _refreshToken = prefs.getString(_kRefreshTokenKey);
    final userRaw = prefs.getString(_kUserJsonKey);
    if (userRaw != null && userRaw.isNotEmpty) {
      try {
        _currentUser = UserProfile.fromJson(jsonDecode(userRaw) as Map<String, dynamic>);
      } catch (_) {
        _currentUser = null;
      }
    }
  }

  Future<void> setBaseUrl(String rawUrl) async {
    _baseUrl = AppConfig.normalizeBaseUrl(rawUrl);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kBaseUrlKey, _baseUrl);
  }

  Future<void> _saveSession({
    required String access,
    required String refresh,
    required UserProfile user,
  }) async {
    _accessToken = access;
    _refreshToken = refresh;
    _currentUser = user;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kAccessTokenKey, access);
    await prefs.setString(_kRefreshTokenKey, refresh);
    await prefs.setString(_kUserJsonKey, jsonEncode(user.toJson()));
  }

  Future<void> clearSession() async {
    _accessToken = null;
    _refreshToken = null;
    _currentUser = null;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_kAccessTokenKey);
    await prefs.remove(_kRefreshTokenKey);
    await prefs.remove(_kUserJsonKey);
  }

  Uri _buildUri(String path, [Map<String, String>? queryParams]) {
    final normalizedPath = path.startsWith('/') ? path : '/$path';
    final uri = Uri.parse('$_baseUrl$normalizedPath');
    if (queryParams == null || queryParams.isEmpty) {
      return uri;
    }
    return uri.replace(queryParameters: queryParams);
  }

  Map<String, String> _headers({bool jsonBody = true, bool withAuth = true}) {
    final headers = <String, String>{
      'Accept': 'application/json',
    };
    if (jsonBody) {
      headers['Content-Type'] = 'application/json';
    }
    if (withAuth && _accessToken != null && _accessToken!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $_accessToken';
    }
    return headers;
  }

  Future<bool> refreshAccessToken() async {
    final refresh = _refreshToken;
    if (refresh == null || refresh.isEmpty) {
      return false;
    }
    final resp = await _http.post(
      _buildUri('/api/auth/refresh/'),
      headers: _headers(withAuth: false),
      body: jsonEncode({'refresh': refresh}),
    );
    if (resp.statusCode == 200) {
      final data = jsonDecode(resp.body) as Map<String, dynamic>;
      _accessToken = data['access'] as String?;
      if (data['refresh'] is String) {
        _refreshToken = data['refresh'] as String;
      }
      final prefs = await SharedPreferences.getInstance();
      if (_accessToken != null) {
        await prefs.setString(_kAccessTokenKey, _accessToken!);
      }
      if (_refreshToken != null) {
        await prefs.setString(_kRefreshTokenKey, _refreshToken!);
      }
      return _accessToken != null && _accessToken!.isNotEmpty;
    }
    await clearSession();
    return false;
  }

  Future<UserProfile> login(String username, String password) async {
    final resp = await _http.post(
      _buildUri('/api/auth/login/'),
      headers: _headers(withAuth: false),
      body: jsonEncode({'username': username, 'password': password}),
    );
    final decoded = _decodeBody(resp);
    if (resp.statusCode != 200) {
      throw ApiException(resp.statusCode, _extractError(decoded, resp.statusCode));
    }
    final map = decoded as Map<String, dynamic>;
    final user = UserProfile.fromJson(map['user'] as Map<String, dynamic>);
    await _saveSession(
      access: map['access'] as String,
      refresh: map['refresh'] as String,
      user: user,
    );
    return user;
  }

  Future<dynamic> requestJson(
    String method,
    String path, {
    Map<String, String>? queryParams,
    Map<String, dynamic>? body,
    bool retryOnUnauthorized = true,
  }) async {
    final uri = _buildUri(path, queryParams);
    final encodedBody = body != null ? jsonEncode(body) : null;
    final headers = _headers();

    late http.Response resp;
    switch (method.toUpperCase()) {
      case 'GET':
        resp = await _http.get(uri, headers: headers);
        break;
      case 'POST':
        resp = await _http.post(uri, headers: headers, body: encodedBody);
        break;
      case 'PUT':
        resp = await _http.put(uri, headers: headers, body: encodedBody);
        break;
      case 'PATCH':
        resp = await _http.patch(uri, headers: headers, body: encodedBody);
        break;
      case 'DELETE':
        resp = await _http.delete(uri, headers: headers);
        break;
      default:
        throw ArgumentError('Unsupported HTTP method: $method');
    }

    if (resp.statusCode == 401 && retryOnUnauthorized && await refreshAccessToken()) {
      return requestJson(
        method,
        path,
        queryParams: queryParams,
        body: body,
        retryOnUnauthorized: false,
      );
    }

    if (resp.statusCode == 204 || resp.body.isEmpty) {
      if (resp.statusCode >= 200 && resp.statusCode < 300) {
        return null;
      }
      throw ApiException(resp.statusCode, 'Request failed (${resp.statusCode}).');
    }

    final decoded = _decodeBody(resp);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw ApiException(resp.statusCode, _extractError(decoded, resp.statusCode));
    }
    return decoded;
  }

  Future<dynamic> uploadMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required Uint8List bytes,
    bool retryOnUnauthorized = true,
  }) async {
    final request = http.MultipartRequest('POST', _buildUri(path));
    if (_accessToken != null && _accessToken!.isNotEmpty) {
      request.headers['Authorization'] = 'Bearer $_accessToken';
    }
    request.fields.addAll(fields);
    request.files.add(http.MultipartFile.fromBytes(fileField, bytes, filename: filename));

    final streamed = await _http.send(request);
    final resp = await http.Response.fromStream(streamed);

    if (resp.statusCode == 401 && retryOnUnauthorized && await refreshAccessToken()) {
      return uploadMultipart(
        path,
        fields: fields,
        fileField: fileField,
        filename: filename,
        bytes: bytes,
        retryOnUnauthorized: false,
      );
    }

    final decoded = _decodeBody(resp);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw ApiException(resp.statusCode, _extractError(decoded, resp.statusCode));
    }
    return decoded;
  }

  Future<Uint8List> downloadBytes(String absoluteOrRelativeUrl, {bool retryOnUnauthorized = true}) async {
    final uri = absoluteOrRelativeUrl.startsWith('http')
        ? Uri.parse(absoluteOrRelativeUrl)
        : _buildUri(absoluteOrRelativeUrl);
    final resp = await _http.get(uri, headers: _headers(jsonBody: false));

    if (resp.statusCode == 401 && retryOnUnauthorized && await refreshAccessToken()) {
      return downloadBytes(absoluteOrRelativeUrl, retryOnUnauthorized: false);
    }

    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw ApiException(resp.statusCode, 'Failed to download file (${resp.statusCode}).');
    }
    return resp.bodyBytes;
  }

  dynamic _decodeBody(http.Response resp) {
    if (resp.body.isEmpty) return null;
    try {
      return jsonDecode(utf8.decode(resp.bodyBytes));
    } catch (_) {
      return {'detail': resp.body};
    }
  }

  String _extractError(dynamic decoded, int statusCode) {
    if (decoded is Map<String, dynamic>) {
      if (decoded['detail'] != null) {
        return decoded['detail'].toString();
      }
      for (final entry in decoded.entries) {
        final val = entry.value;
        if (val is List && val.isNotEmpty) {
          return '${entry.key}: ${val.first}';
        }
        if (val != null) {
          return '${entry.key}: $val';
        }
      }
    }
    return 'Request failed with status $statusCode.';
  }
}
