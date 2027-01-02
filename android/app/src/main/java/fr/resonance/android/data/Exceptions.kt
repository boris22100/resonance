package fr.resonance.android.data

open class QobuzException(message: String) : Exception(message)

class QobuzAuthException : QobuzException("Jeton Qobuz refusé")

class QobuzNetworkException : QobuzException("Qobuz inaccessible")

class QobuzConfigException : QobuzException("Configuration Qobuz indisponible")

class QobuzResponseException(val statusCode: Int) : QobuzException("Qobuz : HTTP $statusCode")

class QobuzConfigurationRejectedException : QobuzException("Configuration Qobuz refusée")

open class DownloadException(message: String, val retryable: Boolean = false) : Exception(message)
