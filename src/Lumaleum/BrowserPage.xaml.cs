using System;
using System.Threading.Tasks;
using Windows.Storage.Streams;
using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Windows.UI.Xaml.Media.Imaging;
using Windows.UI.Xaml.Media;
using Windows.UI.Xaml.Navigation;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class BrowserPage : Page
    {
        private BrowserApiClient _api;
        private TabItem _currentTab;
        private string _currentField;
        private bool _isNavigating;
        private DispatcherTimer _pollTimer;
        private string _lastEtag = string.Empty;
        private bool _pollInProgress;
        private bool _isInteracting;
        private bool _pageActive;

        public BrowserPage()
        {
            this.InitializeComponent();
            LoadSettings();
            _pollTimer = new DispatcherTimer();
            _pollTimer.Interval = System.TimeSpan.FromSeconds(2);
            _pollTimer.Tick += OnPollTick;
        }

        private void LoadSettings()
        {
            _api = new BrowserApiClient(ServerSettings.Load());
        }

        protected override async void OnNavigatedTo(NavigationEventArgs e)
        {
            _pageActive = true;
            _lastEtag = string.Empty;
            _pollTimer.Stop();
            LoadSettings();
            _currentTab = TabManager.Current.GetActiveTab();
            if (_currentTab != null && !string.IsNullOrEmpty(_currentTab.Url))
            {
                await RenderAsync(_currentTab.Url);
            }
            else
            {
                LoadingText.Text = "Введите адрес в строке выше";
                LoadingText.Visibility = Visibility.Visible;
            }
            StartPollingIfPossible();
        }

        protected override void OnNavigatedFrom(NavigationEventArgs e)
        {
            _pageActive = false;
            _pollTimer.Stop();
            base.OnNavigatedFrom(e);
        }

        public async Task NavigateAsync(string input)
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (string.IsNullOrWhiteSpace(input))
            {
                return;
            }
            var url = NormalizeUrl(input);
            var newTab = _currentTab == null || string.IsNullOrEmpty(_currentTab.Url);
            if (_currentTab != null)
            {
                _currentTab.Url = url;
                _currentTab.Title = url;
                _currentTab.LastVisited = DateTime.Now;
            }
            HistoryStore.Current.Add(url, url);
            await RenderAsync(url, newTab);
        }

        public async Task RefreshAsync()
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (_currentTab != null && !string.IsNullOrEmpty(_currentTab.Url))
            {
                await RenderAsync(_currentTab.Url);
            }
        }

        public async Task GoBackAsync()
        {
            await NavigateHistoryAsync(true);
        }

        public async Task GoForwardAsync()
        {
            await NavigateHistoryAsync(false);
        }

        private async Task NavigateHistoryAsync(bool goBack)
        {
            if (_isNavigating || _currentTab == null || string.IsNullOrEmpty(_currentTab.Url))
            {
                return;
            }
            _pollTimer.Stop();
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            _isNavigating = true;
            try
            {
                LoadSettings();
                var result = goBack
                    ? await _api.GoBackAsync(_currentTab.Url)
                    : await _api.GoForwardAsync(_currentTab.Url);
                if (result != null && !string.IsNullOrEmpty(result.Url))
                {
                    _currentTab.Url = result.Url;
                    _currentTab.LastVisited = DateTime.Now;
                    await RenderPageAsync(result.Url);
                    UpdateMainPageAddress();
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isNavigating = false;
                StartPollingIfPossible();
            }
        }

        private void UpdateMainPageAddress()
        {
            var parent = VisualTreeHelper.GetParent(this);
            while (parent != null)
            {
                var mainPage = parent as MainPage;
                if (mainPage != null)
                {
                    mainPage.UpdateAddressBar();
                    return;
                }
                parent = VisualTreeHelper.GetParent(parent);
            }
        }

        private string NormalizeUrl(string input)
        {
            if (input.StartsWith("http://") || input.StartsWith("https://"))
            {
                return input;
            }
            if (input.Contains(".") && !input.Contains(" "))
            {
                return "https://" + input;
            }
            return "https://www.startpage.com/sp/search?query=" + Uri.EscapeDataString(input);
        }

        private static string DescribeError(Exception ex)
        {
            var apiException = ex as BrowserApiException;
            if (apiException != null)
            {
                return "HTTP " + (int)apiException.StatusCode + " " + apiException.StatusCode
                    + (string.IsNullOrWhiteSpace(apiException.ResponseBody)
                        ? string.Empty
                        : ": " + apiException.ResponseBody);
            }
            return ex.Message;
        }

        private async Task SetScreenshotAsync(byte[] screenshot, bool showLoading = true)
        {
            using (var stream = new InMemoryRandomAccessStream())
            {
                using (var writer = new DataWriter(stream))
                {
                    writer.WriteBytes(screenshot);
                    await writer.StoreAsync();
                    writer.DetachStream();
                }
                stream.Seek(0);
                var bitmap = new BitmapImage();
                await bitmap.SetSourceAsync(stream);
                PageImage.Source = bitmap;
            }
            PageImage.Visibility = Visibility.Visible;
            if (showLoading)
            {
                LoadingText.Visibility = Visibility.Collapsed;
            }
        }

        private bool CanPoll()
        {
            return _pageActive && !_isNavigating && !_isInteracting && !_pollInProgress
                && _currentTab != null && !string.IsNullOrEmpty(_currentTab.Url)
                && InputPanel.Visibility == Visibility.Collapsed;
        }

        private void StartPollingIfPossible()
        {
            if (_pageActive && !_isNavigating && !_isInteracting
                && _currentTab != null && !string.IsNullOrEmpty(_currentTab.Url)
                && InputPanel.Visibility == Visibility.Collapsed)
            {
                _pollTimer.Start();
            }
        }

        private async void OnPollTick(object sender, object e)
        {
            if (!CanPoll())
            {
                return;
            }
            var pollUrl = _currentTab.Url;
            _pollInProgress = true;
            try
            {
                var result = await _api.PollFrameAsync(pollUrl, _lastEtag);
                if (!_pageActive || _isNavigating || _isInteracting
                    || InputPanel.Visibility != Visibility.Collapsed
                    || _currentTab == null || _currentTab.Url != pollUrl
                    || result == null || result.NotModified)
                {
                    return;
                }
                if (result.Screenshot != null && result.Screenshot.Length > 0)
                {
                    await SetScreenshotAsync(result.Screenshot, false);
                    if (!string.IsNullOrEmpty(result.ETag))
                    {
                        _lastEtag = result.ETag;
                    }
                    if (!string.IsNullOrEmpty(result.Url) && _currentTab.Url != result.Url)
                    {
                        _currentTab.Url = result.Url;
                        UpdateMainPageAddress();
                    }
                }
            }
            catch (Exception)
            {
            }
            finally
            {
                _pollInProgress = false;
            }
        }

        private async Task RenderAsync(string url, bool newTab = false)
        {
            StatusText.Text = string.Empty;
            StatusText.Visibility = Visibility.Collapsed;
            if (_isNavigating)
            {
                return;
            }
            _pollTimer.Stop();
            _isNavigating = true;
            try
            {
                await RenderPageAsync(url, newTab);
            }
            finally
            {
                _isNavigating = false;
                StartPollingIfPossible();
            }
        }

        private async Task RenderPageAsync(string url, bool newTab = false)
        {
            LoadSettings();
            var settings = ServerSettings.Load();
            LoadingText.Text = "Загрузка…";
            LoadingText.Visibility = Visibility.Visible;
            PageImage.Visibility = Visibility.Collapsed;
            try
            {
                var quality = settings.LowDataMode ? 40 : settings.Quality;
                var result = await _api.RenderAsync(url, quality, newTab);
                if (result.Screenshot != null && result.Screenshot.Length > 0)
                {
                    await SetScreenshotAsync(result.Screenshot);
                    _lastEtag = string.Empty;
                    if (_currentTab != null && !string.IsNullOrEmpty(result.Title))
                    {
                        _currentTab.Title = result.Title;
                    }
                }
                else
                {
                    LoadingText.Text = "Пустой ответ сервера";
                    LoadingText.Visibility = Visibility.Visible;
                }
            }
            catch (Exception ex)
            {
                LoadingText.Text = "Ошибка: " + DescribeError(ex);
                LoadingText.Visibility = Visibility.Visible;
            }
        }

        private async void OnScrollUpClick(object sender, RoutedEventArgs e)
        {
            await ScrollPageAsync(-400);
        }

        private async void OnScrollDownClick(object sender, RoutedEventArgs e)
        {
            await ScrollPageAsync(400);
        }

        private async Task ScrollPageAsync(int deltaY)
        {
            if (_isNavigating || _currentTab == null || string.IsNullOrEmpty(_currentTab.Url))
            {
                return;
            }
            _pollTimer.Stop();
            _isNavigating = true;
            try
            {
                LoadSettings();
                var result = await _api.ScrollAsync(_currentTab.Url, deltaY);
                if (result != null && result.Screenshot != null && result.Screenshot.Length > 0)
                {
                    await SetScreenshotAsync(result.Screenshot);
                    _lastEtag = string.Empty;
                    StatusText.Visibility = Visibility.Collapsed;
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isNavigating = false;
                StartPollingIfPossible();
            }
        }

        private async void OnPageTapped(object sender, Windows.UI.Xaml.Input.TappedRoutedEventArgs e)
        {
            if (_isNavigating || _isInteracting || _currentTab == null || string.IsNullOrEmpty(_currentTab.Url))
            {
                return;
            }
            _pollTimer.Stop();
            var position = e.GetPosition(PageImage);
            var x = (int)(position.X / PageImage.ActualWidth * 390);
            var y = (int)(position.Y / PageImage.ActualHeight * 844);
            _isInteracting = true;
            try
            {
                LoadSettings();
                var result = await _api.TapAsync(_currentTab.Url, x, y);
                if (result == null)
                {
                    return;
                }
                switch (result.Action)
                {
                    case "input":
                        _currentField = result.FieldName;
                        InputBox.Text = result.Value ?? string.Empty;
                        InputPanel.Visibility = Visibility.Visible;
                        InputBox.Focus(FocusState.Programmatic);
                        break;
                    case "navigate":
                        if (!string.IsNullOrEmpty(result.Url))
                        {
                            await NavigateAsync(result.Url);
                        }
                        break;
                    case "download":
                        if (!string.IsNullOrEmpty(result.DownloadUrl))
                        {
                            StatusText.Text = "Скачивание файла…";
                            StatusText.Visibility = Visibility.Visible;
                            var path = await _api.DownloadFileAsync(result.DownloadUrl);
                            StatusText.Text = "Сохранено: " + path;
                            StatusText.Visibility = Visibility.Visible;
                        }
                        break;
                    case "submit":
                        await RefreshAsync();
                        break;
                    default:
                        await RefreshAsync();
                        break;
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isInteracting = false;
                StartPollingIfPossible();
            }
        }

        private void OnInputCancel(object sender, RoutedEventArgs e)
        {
            InputPanel.Visibility = Visibility.Collapsed;
            InputBox.Text = string.Empty;
            _currentField = string.Empty;
            StartPollingIfPossible();
        }

        private async void OnInputSubmit(object sender, RoutedEventArgs e)
        {
            var text = InputBox.Text;
            InputPanel.Visibility = Visibility.Collapsed;
            InputBox.Text = string.Empty;
            if (_isInteracting || _currentTab == null || string.IsNullOrEmpty(_currentField))
            {
                return;
            }
            _pollTimer.Stop();
            _isInteracting = true;
            try
            {
                LoadSettings();
                var result = await _api.TypeTextAsync(_currentTab.Url, _currentField, text);
                if (result != null && result.Action == "submit")
                {
                    if (!string.IsNullOrEmpty(result.Url))
                    {
                        await NavigateAsync(result.Url);
                    }
                    else
                    {
                        await RefreshAsync();
                    }
                }
                else
                {
                    await RefreshAsync();
                }
            }
            catch (Exception ex)
            {
                StatusText.Text = "Ошибка: " + DescribeError(ex);
                StatusText.Visibility = Visibility.Visible;
            }
            finally
            {
                _isInteracting = false;
                StartPollingIfPossible();
            }
        }
    }
}
