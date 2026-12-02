import socket
from unittest.mock import patch, MagicMock

from parameterized import parameterized

from server.connection import absolutise_url, check, MAX_REDIRECTS


class ConnnectionTest:
  url = 'gemini://foo.gemini.fake'

  @parameterized.expand(
      (('gemini://server.fake/', '/foo/bar.gmi',
        'gemini://server.fake/foo/bar.gmi'),
       ('gemini://server.fake/foo/baz', 'bar.gmi',
        'gemini://server.fake/foo/bar.gmi'), ('gemini://server.fake', 'foo/bar',
                                              'gemini://server.fake/foo/bar')))
  def test_absolutise_url(self, base, relative, expected):
    actual = absolutise_url(base, relative)
    assert actual == expected

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    fp = MagicMock()
    s.makefile.return_value = fp
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    fp.readline.return_value = b'20 text/gemini'

    actual = check(self.url)
    assert (True, None) == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_host_not_found(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    s.sendall.side_effect = socket.gaierror

    actual = check(self.url)
    assert (
        False,
        'Could not find any server at that address (HOST_NOT_FOUND)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_host_timeout_error(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    s.sendall.side_effect = TimeoutError

    actual = check(self.url)
    assert (
        False,
        'Could not connect to the site after 30 seconds (TIMEOUT)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_connection_refused(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    s.sendall.side_effect = ConnectionRefusedError

    actual = check(self.url)
    assert (False, 'Connection refused by server (CONN_REFUSED)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_os_error(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    s.sendall.side_effect = OSError

    actual = check(self.url)
    assert (False,
            'An unknown networking error occurred (NET_UNKNOWN)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_follows_redirects(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    fp = MagicMock()
    s.makefile.return_value = fp
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    fp.readline.side_effect = (b'30 /',) * (MAX_REDIRECTS - 1) + (
        b'20 text/gemini',)

    actual = check(self.url)
    assert (True, None) == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_max_redirects(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    fp = MagicMock()
    s.makefile.return_value = fp
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    fp.readline.side_effect = (b'30 /',) * 2 * MAX_REDIRECTS

    actual = check(self.url)
    assert (False, 'Too many redirects, > 10 (EXCESS_REDIR)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_status_40(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    fp = MagicMock()
    s.makefile.return_value = fp
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    fp.readline.return_value = b'40 Bad Request'

    actual = check(self.url)
    assert (False, 'Error returned from the server (SERVER_ERROR)') == actual

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_status_51(self, mock_ssl, mock_socket):
    s = MagicMock()
    context = MagicMock()
    fp = MagicMock()
    s.makefile.return_value = fp
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context
    fp.readline.return_value = b'51 Not Found'

    actual = check(self.url)
    assert (False, 'Error returned from the server (SERVER_ERROR)') == actual

  def mock_header(self, mock_ssl, header):
    s = MagicMock()
    context = MagicMock()
    s.makefile.return_value.readline.return_value = header
    context.wrap_socket.return_value = s
    mock_ssl.SSLContext.return_value = context

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_explicit_port(self, mock_ssl, mock_socket):
    self.mock_header(mock_ssl, b'20 text/gemini')

    assert (True, None) == check('gemini://foo.gemini.fake:1966/path')
    mock_socket.assert_called_once_with(('foo.gemini.fake', 1966), timeout=30)

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_default_port(self, mock_ssl, mock_socket):
    self.mock_header(mock_ssl, b'20 text/gemini')

    check(self.url)
    mock_socket.assert_called_once_with(('foo.gemini.fake', 1965), timeout=30)

  @parameterized.expand([('https://foo.fake',), ('foo.fake',),
                         ('gemini://',)])
  @patch('server.connection.socket.create_connection')
  def test_check_not_gemini(self, url, mock_socket):
    assert (False, 'Not a Gemini url (BAD_URL)') == check(url)
    mock_socket.assert_not_called()

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_redirect_to_non_gemini(self, mock_ssl, mock_socket):
    self.mock_header(mock_ssl, b'31 https://foo.fake/')

    assert (False, 'Not a Gemini url (BAD_URL)') == check(self.url)

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_status_without_meta(self, mock_ssl, mock_socket):
    self.mock_header(mock_ssl, b'51\r\n')

    assert (False,
            'Error returned from the server (SERVER_ERROR)') == check(self.url)

  @patch('server.connection.socket.create_connection')
  @patch('server.connection.ssl')
  def test_check_empty_response(self, mock_ssl, mock_socket):
    self.mock_header(mock_ssl, b'')

    assert (False, 'Empty response from the server (BAD_RESPONSE)') == check(
        self.url)
