using Windows.UI.Xaml;
using Windows.UI.Xaml.Controls;
using Lumaleum.Models;
using Lumaleum.Services;

namespace Lumaleum
{
    public sealed partial class BookmarksPage : Page
    {
        public BookmarksPage()
        {
            this.InitializeComponent();
            BookmarksList.ItemsSource = BookmarkStore.Current.Entries;
        }

        private void OnBackClick(object sender, RoutedEventArgs e)
        {
            Frame.GoBack();
        }

        private void OnItemClick(object sender, ItemClickEventArgs e)
        {
            var item = e.ClickedItem as BookmarkItem;
            if (item != null)
            {
                TabManager.Current.AddTab(item.Url, item.Title);
                Frame.Navigate(typeof(MainPage));
            }
        }

        private void OnRemoveClick(object sender, RoutedEventArgs e)
        {
            var button = sender as Button;
            var item = button?.Tag as BookmarkItem;
            if (item != null)
            {
                BookmarkStore.Current.Remove(item);
                BookmarkStore.Current.Save();
            }
        }
    }
}
