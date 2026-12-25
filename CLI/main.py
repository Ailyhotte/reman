import asyncio

from api_client import (
    fetch_tmdb_results,
)
from radarr import lookup_radarr_movie, search_and_grab_radarr
from sonarr import (
    lookup_sonarr_serie,
    lookup_sonarr_seasons,
    search_and_grab_sonarr,
)


async def main() -> None:
    ######################
    # Recherche du media #
    ######################

    media_query = input("nom du media : ")
    medias = await fetch_tmdb_results(media_query)
    if medias == []:
        print("Aucun résultat")
        return
    for i in medias:
        print(
            (i.get("title") + " | movie")
            if i.get("title")
            else (i.get("name") + " | serie")
        )
        print("##################")

    choice = -1
    while not (0 <= choice <= (len(medias) - 1)):
        choice = int(input("choisir le media : "))

    media = medias[choice]

    if media.get("title"):  # movie
        movie_id = await lookup_radarr_movie(media=media)
        if not movie_id:
            return
        await search_and_grab_radarr(movie_id=movie_id)

    else:  # tv_serie
        serie_id = await lookup_sonarr_serie(media=media)
        if not serie_id:
            return
        non_downloaded_seasons = await lookup_sonarr_seasons(serie_id=serie_id)
        print("Non downloaded seasons : ", non_downloaded_seasons)
        if non_downloaded_seasons:
            choice = int(input("Choose one to search : "))
            while not (choice in non_downloaded_seasons):
                choice = int(
                    input(f"Choose one to search in  {non_downloaded_seasons} : ")
                )

        await search_and_grab_sonarr(serie_id=serie_id, season_number=choice)


if __name__ == "__main__":
    asyncio.run(main())
