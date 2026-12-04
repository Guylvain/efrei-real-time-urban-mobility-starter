// Pipeline CI/CD : tests -> SonarQube (Quality Gate) -> images Docker -> Docker Hub -> K3s.
// Credentials Jenkins attendues (saisies par l'utilisateur, docs/installation-poste.md) :
//   sonar-token     Secret text        jeton d'analyse SonarQube
//   dockerhub       Username/password  compte Docker Hub + jeton d'accès
//   kubeconfig-k3s  Secret file        kubeconfig de K3s (scripts/install-k3s.sh)
// Aucun secret n'est écrit dans le dépôt ni affiché : Jenkins masque les valeurs liées, et aucune
// commande ne les passe en argument visible.
pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 45, unit: 'MINUTES')
    }

    // Jenkins est local (pas de webhook GitHub possible) : il regarde la branche toutes les 2 min.
    triggers {
        pollSCM('H/2 * * * *')
    }

    environment {
        SONAR_HOST_URL = 'http://sonarqube:9000'
        K8S_NAMESPACE  = 'urban-mobility'
        API_HEALTH_URL = 'http://k3s.local:30800/api/health'
        DASHBOARD_URL  = 'http://k3s.local:30851/_stcore/health'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_SHORT   = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
                    env.APP_VERSION = readFile('VERSION').trim()
                    env.IMAGE_TAG   = "${env.APP_VERSION}-${env.GIT_SHORT}"
                    currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.IMAGE_TAG}"
                }
                echo "Version construite : ${env.IMAGE_TAG}"
            }
        }

        stage('Préparation') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install --quiet --upgrade pip
                    pip install --quiet -r requirements-dev.txt
                '''
            }
        }

        stage('Tests') {
            steps {
                sh '''
                    . .venv/bin/activate
                    pytest --junitxml=reports/junit.xml
                '''
            }
            post {
                always {
                    junit 'reports/junit.xml'
                    archiveArtifacts artifacts: 'coverage.xml', allowEmptyArchive: true
                }
            }
        }

        stage('Analyse SonarQube') {
            steps {
                withCredentials([string(credentialsId: 'sonar-token', variable: 'SONAR_TOKEN')]) {
                    // sonar.qualitygate.wait : le scanner attend le verdict du Quality Gate et
                    // échoue s'il est rouge, ce qui arrête le pipeline ici.
                    sh '''
                        sonar-scanner \
                          -Dsonar.host.url="$SONAR_HOST_URL" \
                          -Dsonar.projectVersion="$IMAGE_TAG" \
                          -Dsonar.qualitygate.wait=true \
                          -Dsonar.qualitygate.timeout=300
                    '''
                }
            }
        }

        stage('Build Docker') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub',
                        usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    sh '''
                        docker build -f data_pipeline/Dockerfile -t "$DOCKERHUB_USER/urban-mobility-etl:$IMAGE_TAG" .
                        docker build -f backend/Dockerfile       -t "$DOCKERHUB_USER/urban-mobility-api:$IMAGE_TAG" .
                        docker build -f frontend/Dockerfile      -t "$DOCKERHUB_USER/urban-mobility-dashboard:$IMAGE_TAG" .
                    '''
                }
            }
        }

        stage('Publication Docker Hub') {
            when { expression { env.GIT_BRANCH == null || env.GIT_BRANCH.endsWith('dev') } }
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub',
                        usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    // Connexion dans un dossier propre au build, effacé juste après.
                    sh '''
                        export DOCKER_CONFIG="$WORKSPACE/.docker"
                        printf '%s' "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USER" --password-stdin
                        for c in etl api dashboard; do
                          docker push "$DOCKERHUB_USER/urban-mobility-$c:$IMAGE_TAG"
                        done
                        docker logout
                        rm -rf "$DOCKER_CONFIG"
                    '''
                }
            }
        }

        stage('Déploiement K3s') {
            when { expression { env.GIT_BRANCH == null || env.GIT_BRANCH.endsWith('dev') } }
            steps {
                withCredentials([
                        file(credentialsId: 'kubeconfig-k3s', variable: 'KUBECONFIG'),
                        usernamePassword(credentialsId: 'dockerhub',
                            usernameVariable: 'DOCKERHUB_USER', passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    sh 'bash scripts/deploy-k8s.sh "$DOCKERHUB_USER" "$IMAGE_TAG"'
                }
            }
        }

        stage('Vérification') {
            when { expression { env.GIT_BRANCH == null || env.GIT_BRANCH.endsWith('dev') } }
            steps {
                withCredentials([file(credentialsId: 'kubeconfig-k3s', variable: 'KUBECONFIG')]) {
                    sh '''
                        kubectl -n "$K8S_NAMESPACE" get pods
                        echo "Santé de l'API :"
                        curl -fsS --retry 12 --retry-delay 5 --retry-all-errors "$API_HEALTH_URL"
                        echo
                        echo "Santé du dashboard :"
                        curl -fsS --retry 12 --retry-delay 5 --retry-all-errors "$DASHBOARD_URL"
                        echo
                        kubectl -n "$K8S_NAMESPACE" get deployments \
                          -o custom-columns='NOM:.metadata.name,IMAGE:.spec.template.spec.containers[0].image,PRÊTS:.status.readyReplicas'
                    '''
                }
            }
        }
    }

    post {
        always {
            sh 'rm -rf .docker .deploy-k8s'
        }
        success {
            echo "Version ${env.IMAGE_TAG} testée, analysée, publiée et déployée."
        }
        failure {
            echo 'Pipeline en échec : voir le premier stage rouge. Rien de neuf n\'est déployé après un échec.'
        }
    }
}
