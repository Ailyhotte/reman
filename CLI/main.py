import asyncio

from api_client import (
    fetch_tmdb_results,
)
from radarr import check_availability_radarr, search_and_grab_radarr
from sonarr import (
    check_availability_sonarr,
    check_seasons_availability_sonarr,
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
            else (i.get("name") + " | show")
        )
        print("##################")

    choice = -1
    while not (0 <= choice <= (len(medias) - 1)):
        choice = int(input("choisir le media : "))

    media = medias[choice]

    if media.get("title"):  # movie
        movie_id = await check_availability_radarr(media=media)
        if not movie_id:
            return
        await search_and_grab_radarr(movie_id=movie_id)

    else:  # tv_show
        show_id = await check_availability_sonarr(media=media)
        if not show_id:
            return
        non_downloaded_seasons = await check_seasons_availability_sonarr(
            show_id=show_id
        )
        print("Non downloaded seasons : ", non_downloaded_seasons)
        if non_downloaded_seasons:
            choice = int(input("Choose one to search : "))
            while not (choice in non_downloaded_seasons):
                choice = int(
                    input(f"Choose one to search in  {non_downloaded_seasons} : ")
                )

        await search_and_grab_sonarr(show_id=show_id, season_number=choice)


if __name__ == "__main__":
    asyncio.run(main())
