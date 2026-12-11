class AppConfig {
  static const String defaultBaseUrl = 'https://tenant-management-4bt5.onrender.com';

  static String normalizeBaseUrl(String raw) {
    var url = raw.trim();
    if (url.isEmpty) {
      return defaultBaseUrl;
    }
    while (url.endsWith('/')) {
      url = url.substring(0, url.length - 1);
    }
    return url;
  }
}
