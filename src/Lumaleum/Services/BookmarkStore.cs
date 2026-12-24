using System;
using System.Collections.ObjectModel;
using System.Linq;
using System.Threading.Tasks;
using Windows.Storage;
using Lumaleum.Models;

namespace Lumaleum.Services
{
    public sealed class BookmarkStore
    {
        private const string FileName = "bookmarks.json";
        private static BookmarkStore _current;

        public static BookmarkStore Current
        {
            get
            {
                if (_current == null)
                {
                    _current = new BookmarkStore();
                    _current.Load();
                }
                return _current;
            }
        }

        public ObservableCollection<BookmarkItem> Entries { get; } = new ObservableCollection<BookmarkItem>();

        public bool Contains(string url)
        {
            return Entries.Any(b => b.Url == url);
        }

        public void Add(string url, string title)
        {
            if (Contains(url))
            {
                return;
            }
            Entries.Insert(0, new BookmarkItem { Url = url, Title = title ?? url });
        }

        public void Remove(BookmarkItem item)
        {
            Entries.Remove(item);
        }

        public void Save()
        {
            SaveAsync().DoNotWait();
        }

        private async Task SaveAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.CreateFileAsync(FileName, CreationCollisionOption.ReplaceExisting);
                var arr = new Windows.Data.Json.JsonArray();
                foreach (var item in Entries)
                {
                    var obj = new Windows.Data.Json.JsonObject();
                    obj.SetNamedValue("url", Windows.Data.Json.JsonValue.CreateStringValue(item.Url));
                    obj.SetNamedValue("title", Windows.Data.Json.JsonValue.CreateStringValue(item.Title));
                    obj.SetNamedValue("created", Windows.Data.Json.JsonValue.CreateStringValue(item.CreatedAt.ToString("o")));
                    arr.Add(obj);
                }
                await FileIO.WriteTextAsync(file, arr.Stringify());
            }
            catch
            {
            }
        }

        private void Load()
        {
            LoadAsync().DoNotWait();
        }

        private async Task LoadAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.GetFileAsync(FileName);
                var json = await FileIO.ReadTextAsync(file);
                Entries.Clear();
                var arr = Windows.Data.Json.JsonArray.Parse(json);
                foreach (var value in arr)
                {
                    var obj = value.GetObject();
                    var item = new BookmarkItem
                    {
                        Url = obj.GetNamedValue("url").GetString(),
                        Title = obj.GetNamedValue("title").GetString(),
                    };
                    DateTime parsed;
                    if (DateTime.TryParse(obj.GetNamedValue("created").GetString(), out parsed))
                    {
                        item.CreatedAt = parsed;
                    }
                    Entries.Add(item);
                }
            }
            catch
            {
            }
        }
    }
}
