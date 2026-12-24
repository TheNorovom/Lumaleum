using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class HistoryPage : Page
    {
        public HistoryPage()
        {
            this.InitializeComponent();
            HistoryList.ItemsSource = HistoryStore.Current.Entries;
        }

        private void OnBackClick(object sender, RoutedEventArgs e)
        {
            Frame.GoBack();
        }

        private void OnItemClick(object sender, ItemClickEventArgs e)
        {
            var item = e.ClickedItem as HistoryItem;
            if (item != null)
            {
                var tab = TabManager.Current.AddTab(item.Url, item.Title);
                Frame.Navigate(typeof(MainPage));
            }
        }

        private void OnRemoveClick(object sender, RoutedEventArgs e)
        {
            var button = sender as Button;
            var item = button?.Tag as HistoryItem;
            if (item != null)
            {
                HistoryStore.Current.Remove(item);
                HistoryStore.Current.Save();
            }
        }
    }
}
